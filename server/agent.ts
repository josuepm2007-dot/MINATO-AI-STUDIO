import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { promisify } from 'node:util';
import { createTwoFilesPatch } from 'diff';
import type { ProviderRegistry } from './providers.ts';
import type {
  AgentProposalItem,
  PreparedChange,
  ToolRunResult,
} from './types.ts';
import type { WorkspaceManager } from './workspace.ts';

const execFileAsync = promisify(execFile);

const SHELL_METACHARS = [';', '&&', '||', '|', '`', '$(', '>', '<', '\n', '\r'];
const ALLOWED_COMMANDS = new Set([
  'python',
  'python3',
  'pytest',
  'node',
  'npm',
  'git',
  'ls',
  'cat',
  'head',
  'tail',
  'wc',
  'ruff',
  'flake8',
  'mypy',
]);
const ALLOWED_GIT_SUBCOMMANDS = new Set([
  'status',
  'diff',
  'log',
  'branch',
  'show',
]);
const BLOCKED_PYTHON_FLAGS = new Set(['-c']);
const BLOCKED_NODE_FLAGS = new Set(['-e', '--eval', '-p', '--print']);

function tokenizeCommand(raw: string): string[] {
  const tokens: string[] = [];
  let current = '';
  let quote: '"' | "'" | null = null;
  let escaped = false;

  for (const ch of raw) {
    if (escaped) {
      current += ch;
      escaped = false;
      continue;
    }
    if (ch === '\\' && quote !== "'") {
      escaped = true;
      continue;
    }
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else {
        current += ch;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (/\s/.test(ch)) {
      if (current) {
        tokens.push(current);
        current = '';
      }
      continue;
    }
    current += ch;
  }
  if (quote) {
    throw new Error('Comillas sin cerrar en el comando.');
  }
  if (current) {
    tokens.push(current);
  }
  return tokens;
}

export class AgentTools {
  private workspaceRoot: string;

  constructor(workspaceRoot: string) {
    this.workspaceRoot = path.resolve(workspaceRoot);
    if (
      !fs.existsSync(this.workspaceRoot) ||
      !fs.statSync(this.workspaceRoot).isDirectory()
    ) {
      throw new Error('El proyecto no existe.');
    }
  }

  validateCommand(command: string): string[] {
    const raw = String(command || '').trim();
    if (!raw) {
      throw new Error('El comando está vacío.');
    }
    for (const meta of SHELL_METACHARS) {
      if (raw.includes(meta)) {
        throw new Error(`Operador de shell no permitido: ${meta}`);
      }
    }
    const tokens = tokenizeCommand(raw);
    if (tokens.length === 0) {
      throw new Error('El comando está vacío.');
    }

    const exe = path.basename(tokens[0]);
    if (!ALLOWED_COMMANDS.has(exe)) {
      throw new Error(`Comando no permitido: ${exe}`);
    }
    if (exe === 'git') {
      const sub = tokens[1] || '';
      if (!ALLOWED_GIT_SUBCOMMANDS.has(sub)) {
        throw new Error(`Subcomando git no permitido: ${sub}`);
      }
    }
    if (exe === 'python' || exe === 'python3') {
      if (tokens.slice(1).some((flag) => BLOCKED_PYTHON_FLAGS.has(flag))) {
        throw new Error(
          'La bandera -c no está permitida en terminal controlada.'
        );
      }
      tokens[0] = 'python3';
    }
    if (exe === 'node') {
      if (tokens.slice(1).some((flag) => BLOCKED_NODE_FLAGS.has(flag))) {
        throw new Error(
          'La evaluación inline en node no está permitida en terminal controlada.'
        );
      }
    }
    return tokens;
  }

  async runCommand(
    command: string,
    approved = false,
    timeoutMs = 60_000
  ): Promise<ToolRunResult> {
    if (!approved) {
      throw new Error(
        'La ejecución de comandos requiere aprobación explícita.'
      );
    }
    const tokens = this.validateCommand(command);
    const started = Date.now();
    try {
      const { stdout, stderr } = await execFileAsync(tokens[0], tokens.slice(1), {
        cwd: this.workspaceRoot,
        timeout: timeoutMs,
        maxBuffer: 1024 * 1024,
        env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
      });
      return {
        command,
        returncode: 0,
        stdout: stdout || '',
        stderr: stderr || '',
        duration_ms: Date.now() - started,
        ok: true,
      };
    } catch (err: unknown) {
      const e = err as {
        code?: number | string;
        stdout?: string;
        stderr?: string;
        message?: string;
      };
      const rc = typeof e.code === 'number' ? e.code : 1;
      return {
        command,
        returncode: rc,
        stdout: e.stdout || '',
        stderr: e.stderr || e.message || 'Error al ejecutar comando.',
        duration_ms: Date.now() - started,
        ok: false,
      };
    }
  }

  async runTests(approved = false, target?: string): Promise<ToolRunResult> {
    if (!approved) {
      throw new Error('Ejecutar pruebas requiere aprobación explícita.');
    }
    let cmd = 'python3 -m unittest discover -s tests -v';
    if (target) {
      if (path.isAbsolute(target) || target.includes('..')) {
        throw new Error('Ruta de pruebas no permitida.');
      }
      cmd = `python3 -m unittest ${target} -v`;
    } else if (fs.existsSync(path.join(this.workspaceRoot, 'tests'))) {
      const hasPy = fs
        .readdirSync(path.join(this.workspaceRoot, 'tests'))
        .some((f) => f.endsWith('.py'));
      cmd = hasPy
        ? 'python3 -m unittest discover -s tests -v'
        : 'node --test tests/';
    } else if (fs.existsSync(path.join(this.workspaceRoot, 'package.json'))) {
      cmd = 'npm test';
    }
    return this.runCommand(cmd, true, 120_000);
  }

  async analyzeCode(workspaceManager: WorkspaceManager): Promise<{
    checked_files: number;
    issues: Array<{ file: string; line: number; message: string }>;
    ok: boolean;
  }> {
    const entries = workspaceManager.listFiles('', this.workspaceRoot, 300);
    const issues: Array<{ file: string; line: number; message: string }> = [];
    let checked = 0;

    for (const entry of entries) {
      const lower = entry.path.toLowerCase();
      if (lower.endsWith('.json')) {
        checked += 1;
        try {
          const content = workspaceManager.readFile(entry.path, this.workspaceRoot);
          JSON.parse(content);
        } catch (err: unknown) {
          issues.push({
            file: entry.path,
            line: 0,
            message: err instanceof Error ? err.message : String(err),
          });
        }
      } else if (lower.endsWith('.py')) {
        checked += 1;
        try {
          const full = workspaceManager.safePath(
            entry.path,
            this.workspaceRoot,
            false
          );
          await execFileAsync(
            'python3',
            [
              '-m',
              'py_compile',
              full,
            ],
            {
              cwd: this.workspaceRoot,
              timeout: 10_000,
              env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
            }
          );
        } catch (err: unknown) {
          const e = err as { stderr?: string; message?: string };
          const msg = (e.stderr || e.message || 'SyntaxError').trim();
          const lineMatch = msg.match(/line (\d+)/i);
          issues.push({
            file: entry.path,
            line: lineMatch ? Number(lineMatch[1]) : 0,
            message: msg,
          });
        }
      } else if (lower.endsWith('.js') || lower.endsWith('.mjs')) {
        checked += 1;
        try {
          const full = workspaceManager.safePath(
            entry.path,
            this.workspaceRoot,
            false
          );
          await execFileAsync('node', ['--check', full], {
            cwd: this.workspaceRoot,
            timeout: 10_000,
          });
        } catch (err: unknown) {
          const e = err as { stderr?: string; message?: string };
          issues.push({
            file: entry.path,
            line: 0,
            message: (e.stderr || e.message || 'SyntaxError').trim(),
          });
        }
      }
    }

    return {
      checked_files: checked,
      issues,
      ok: issues.length === 0,
    };
  }
}

export class CodingAgent {
  private workspaceManager: WorkspaceManager;
  private router: ProviderRegistry;
  private workspaceRoot: string;

  constructor(workspaceManager: WorkspaceManager, router: ProviderRegistry) {
    this.workspaceManager = workspaceManager;
    this.router = router;
    this.workspaceRoot = workspaceManager.activeRoot();
  }

  selectRelevantFiles(task: string, maxFiles = 20) {
    const entries = this.workspaceManager.listFiles(
      '',
      this.workspaceRoot,
      300
    );
    const tokens = new Set(
      (task || '').toLowerCase().match(/[a-z0-9_.-]{3,}/g) || []
    );

    const score = (entry: { path: string; size: number }) => {
      const lower = entry.path.toLowerCase();
      let pts = 0;
      for (const tok of tokens) {
        if (lower.includes(tok)) pts += 10;
      }
      if (lower.endsWith('.py') || lower.endsWith('.ts') || lower.endsWith('.js'))
        pts += 3;
      if (lower.startsWith('src/') || lower.startsWith('app/')) pts += 2;
      if (lower.startsWith('tests/')) pts += 1;
      return pts;
    };

    const ranked = [...entries].sort((a, b) => {
      const diff = score(b) - score(a);
      return diff !== 0 ? diff : a.path.localeCompare(b.path);
    });

    const files: Array<{ path: string; content: string }> = [];
    for (const entry of ranked) {
      if (files.length >= maxFiles) break;
      if (entry.size > 100_000) continue;
      try {
        const content = this.workspaceManager.readFile(
          entry.path,
          this.workspaceRoot
        );
        files.push({ path: entry.path, content });
      } catch {
        continue;
      }
    }
    return files;
  }

  async analyze(task: string, provider?: string) {
    const files = this.selectRelevantFiles(task, 25);
    const tree = this.workspaceManager
      .listFiles('', this.workspaceRoot, 150)
      .map((e) => e.path);

    const context = JSON.stringify({ tree, files }, null, 2);
    const result = await this.router.ask(
      [
        {
          role: 'system',
          content: `Eres el agente programador de MINATO AI STUDIO.

Analiza proyectos y propone soluciones técnicas.
No afirmes que ejecutaste pruebas si no las ejecutaste.
No inventes archivos ni funciones.

Devuelve:
1. Diagnóstico.
2. Archivos afectados.
3. Solución propuesta.
4. Riesgos.
5. Código o modificaciones recomendadas.

No realices cambios directamente.`,
        },
        {
          role: 'user',
          content: `TAREA:\n${task}\n\nPROYECTO:\n${context}`,
        },
      ],
      provider
    );
    return result;
  }

  private extractJsonBlock(text: string): Record<string, unknown> {
    const raw = (text || '').trim();
    if (!raw) {
      throw new Error('El proveedor devolvió una respuesta vacía.');
    }
    const fenced = raw.match(/```(?:json)?\s*(\{[\s\S]*?\})\s*```/);
    let candidate = fenced ? fenced[1] : raw;
    if (!candidate.startsWith('{')) {
      const start = candidate.indexOf('{');
      const end = candidate.lastIndexOf('}');
      if (start !== -1 && end > start) {
        candidate = candidate.slice(start, end + 1);
      }
    }
    return JSON.parse(candidate) as Record<string, unknown>;
  }

  static applyEditsToText(
    originalText: string,
    edits: Array<{ search?: string; replace?: string }>
  ): string {
    if (!Array.isArray(edits) || edits.length === 0) {
      throw new Error("La lista de bloques 'edits' está vacía.");
    }
    let updated = originalText;
    for (let i = 0; i < edits.length; i++) {
      const edit = edits[i];
      if (
        !edit ||
        typeof edit.search !== 'string' ||
        !edit.search ||
        typeof edit.replace !== 'string'
      ) {
        throw new Error(`Bloque edit #${i + 1} requiere 'search' y 'replace'.`);
      }
      const parts = updated.split(edit.search);
      const count = parts.length - 1;
      if (count === 0) {
        throw new Error(
          `Bloque search #${i + 1} no encontrado en el archivo.`
        );
      }
      if (count > 1) {
        throw new Error(
          `Bloque search #${i + 1} es ambiguo (${count} coincidencias).`
        );
      }
      updated = parts[0] + edit.replace + parts[1];
    }
    return updated;
  }

  private validateProposedItems(rawChanges: unknown[]): AgentProposalItem[] {
    const validated: AgentProposalItem[] = [];
    for (const raw of rawChanges) {
      if (!raw || typeof raw !== 'object') continue;
      const item = raw as Record<string, unknown>;
      const relPath = String(item.path || '').trim();
      const action = String(item.action || 'modify').trim().toLowerCase();
      const reason = String(item.reason || '').trim();
      const edits = item.edits as
        | Array<{ search?: string; replace?: string }>
        | undefined;
      const content = item.content;

      if (!relPath) continue;
      let target: string;
      try {
        target = this.workspaceManager.safePath(
          relPath,
          this.workspaceRoot,
          false
        );
      } catch {
        continue;
      }

      if (action === 'create' && !fs.existsSync(target)) {
        if (typeof content !== 'string') continue;
        validated.push({
          path: relPath,
          action: 'create',
          reason,
          content,
          mode: 'full',
        });
        continue;
      }

      if (!fs.existsSync(target) || !fs.statSync(target).isFile()) continue;

      let resolvedContent: string | null = null;
      let mode = 'full';

      if (Array.isArray(edits) && edits.length > 0) {
        try {
          const orig = fs.readFileSync(target, 'utf-8');
          resolvedContent = CodingAgent.applyEditsToText(orig, edits);
          mode = `patch (${edits.length} bloque(s))`;
        } catch {
          resolvedContent = null;
        }
      }

      if (resolvedContent === null && typeof content === 'string') {
        resolvedContent = content;
        mode = 'full';
      }

      if (resolvedContent === null) continue;
      validated.push({
        path: relPath,
        action: 'modify',
        reason,
        content: resolvedContent,
        mode,
      });
    }
    return validated;
  }

  async proposeChanges(task: string, provider?: string) {
    const files = this.selectRelevantFiles(task, 20);
    const tree = this.workspaceManager
      .listFiles('', this.workspaceRoot, 150)
      .map((e) => e.path);

    const context = JSON.stringify({ tree, files }, null, 2);
    const result = await this.router.ask(
      [
        {
          role: 'system',
          content: `Eres el agente programador autónomo de MINATO AI STUDIO.
Tu tarea es proponer modificaciones concretas y seguras sobre el proyecto.
Responde ÚNICAMENTE con un objeto JSON válido con esta estructura exacta:
{
  "summary": "Resumen breve de los cambios",
  "changes": [
    {
      "path": "ruta/relativa/del/archivo.py",
      "action": "modify",
      "reason": "Por qué se cambia",
      "edits": [
        {
          "search": "fragmento exacto existente y único en el archivo",
          "replace": "fragmento de reemplazo"
        }
      ]
    }
  ]
}
Reglas:
- Para modificar archivos existentes prefiere "edits" (bloques exactos "search"/"replace") en vez de reescribir archivos grandes; también puedes usar "content" completo para archivos nuevos ("action": "create") o pequeños.
- Usa únicamente rutas relativas dentro del proyecto (sin '..' ni rutas absolutas).
- No afirmes haber ejecutado pruebas ni modificado archivos.`,
        },
        {
          role: 'user',
          content: `INSTRUCCIÓN:\n${task}\n\nPROYECTO:\n${context}`,
        },
      ],
      provider
    );

    const parsed = this.extractJsonBlock(result.response);
    const rawChanges = parsed.changes;
    if (!Array.isArray(rawChanges)) {
      throw new Error(
        'La propuesta del agente no contiene una lista válida de cambios.'
      );
    }

    const validated = this.validateProposedItems(rawChanges);
    return {
      summary: String(parsed.summary || '').trim(),
      provider: result.provider,
      model: result.model,
      raw_response: result.response,
      changes: validated,
    };
  }

  async diagnoseAndFix(errorOutput: string, task = '', provider?: string) {
    const tools = new AgentTools(this.workspaceRoot);
    const staticReport = await tools.analyzeCode(this.workspaceManager);
    const files = this.selectRelevantFiles(`${task}\n${errorOutput}`, 20);
    const tree = this.workspaceManager
      .listFiles('', this.workspaceRoot, 150)
      .map((e) => e.path);

    const context = JSON.stringify(
      { tree, static_analysis: staticReport, files },
      null,
      2
    );

    const result = await this.router.ask(
      [
        {
          role: 'system',
          content: `Eres el agente de diagnóstico y corrección de MINATO AI STUDIO.
Analiza el error reportado, el análisis estático y el código fuente del proyecto.
Responde ÚNICAMENTE con un objeto JSON válido con esta estructura exacta:
{
  "summary": "Diagnóstico de la causa raíz y corrección propuesta",
  "changes": [
    {
      "path": "ruta/relativa.py",
      "action": "modify",
      "reason": "Qué corrige este cambio",
      "edits": [
        {
          "search": "fragmento exacto existente",
          "replace": "fragmento corregido"
        }
      ]
    }
  ]
}
Reglas:
- No inventes archivos ni funciones.
- Usa únicamente rutas relativas dentro del proyecto.
- Prefiere "edits" precisos o "content" completo si es archivo nuevo o pequeño.`,
        },
        {
          role: 'user',
          content: `ERROR / SALIDA DE PRUEBAS:\n${errorOutput}\n\nOBJETIVO ADICIONAL:\n${task}\n\nPROYECTO:\n${context}`,
        },
      ],
      provider
    );

    const parsed = this.extractJsonBlock(result.response);
    const rawChanges = Array.isArray(parsed.changes) ? parsed.changes : [];
    const validated = this.validateProposedItems(rawChanges);

    return {
      summary: String(parsed.summary || '').trim(),
      provider: result.provider,
      model: result.model,
      static_analysis: staticReport,
      changes: validated,
    };
  }

  prepareChange(relativePath: string, newContent: string): PreparedChange {
    const target = this.workspaceManager.safePath(
      relativePath,
      this.workspaceRoot,
      false
    );
    if (!fs.existsSync(target) || !fs.statSync(target).isFile()) {
      throw new Error('El archivo no existe.');
    }
    if (fs.statSync(target).size > 2_000_000) {
      throw new Error('Archivo demasiado grande.');
    }
    const bytes = fs.readFileSync(target);
    return {
      path: relativePath,
      action: 'modify',
      original_hash: crypto.createHash('sha256').update(bytes).digest('hex'),
      new_content: newContent,
    };
  }

  prepareCreation(relativePath: string, newContent: string): PreparedChange {
    const target = this.workspaceManager.safePath(
      relativePath,
      this.workspaceRoot,
      false
    );
    if (fs.existsSync(target)) {
      throw new Error('El archivo ya existe.');
    }
    return {
      path: relativePath,
      action: 'create',
      original_hash: null,
      new_content: newContent,
    };
  }

  previewChange(change: PreparedChange): string {
    const target = this.workspaceManager.safePath(
      change.path,
      this.workspaceRoot,
      false
    );
    const baseName = path.basename(target);
    if (change.action === 'create') {
      if (fs.existsSync(target)) {
        throw new Error('El archivo ya existe.');
      }
      const patch = createTwoFilesPatch(
        `original/${baseName}`,
        `modificado/${baseName}`,
        '',
        change.new_content,
        '',
        ''
      );
      return change.new_content === '' ? '' : patch;
    }

    if (!fs.existsSync(target) || !fs.statSync(target).isFile()) {
      throw new Error('Archivo inexistente.');
    }
    const bytes = fs.readFileSync(target);
    const currentHash = crypto.createHash('sha256').update(bytes).digest('hex');
    if (currentHash !== change.original_hash) {
      throw new Error('El archivo cambió desde que se preparó.');
    }
    const originalText = bytes.toString('utf-8');
    if (originalText === change.new_content) {
      return '';
    }
    return createTwoFilesPatch(
      `original/${baseName}`,
      `modificado/${baseName}`,
      originalText,
      change.new_content,
      '',
      ''
    );
  }

  applyChange(
    change: PreparedChange,
    approved = false
  ): { modified: string; backup: string | null; action: 'create' | 'modify' } {
    if (!approved) {
      throw new Error('Se necesita autorización explícita.');
    }
    const target = this.workspaceManager.safePath(
      change.path,
      this.workspaceRoot,
      false
    );
    if (change.action === 'create') {
      const created = this.workspaceManager.createFile(
        change.path,
        change.new_content,
        true,
        this.workspaceRoot
      );
      return { modified: created, backup: null, action: 'create' };
    }

    if (!fs.existsSync(target) || !fs.statSync(target).isFile()) {
      throw new Error('Archivo inexistente.');
    }
    const currentHash = crypto
      .createHash('sha256')
      .update(fs.readFileSync(target))
      .digest('hex');
    if (currentHash !== change.original_hash) {
      throw new Error(
        'El archivo cambió desde que se preparó la modificación.'
      );
    }

    const saved = this.workspaceManager.saveFile(
      change.path,
      change.new_content,
      true,
      this.workspaceRoot
    );
    return { modified: saved.saved, backup: saved.backup, action: 'modify' };
  }

  applyAllChanges(
    proposals: Array<{ path: string; action: 'modify' | 'create'; content: string }>,
    approved = false
  ) {
    if (!approved) {
      throw new Error(
        'Se necesita autorización explícita para aplicar múltiples cambios.'
      );
    }
    if (!Array.isArray(proposals) || proposals.length === 0) {
      throw new Error('No hay cambios propuestos para aplicar.');
    }

    const prepared: PreparedChange[] = [];
    for (const item of proposals) {
      const change =
        item.action === 'create'
          ? this.prepareCreation(item.path, item.content)
          : this.prepareChange(item.path, item.content);
      const diff = this.previewChange(change);
      if (diff) {
        prepared.push(change);
      }
    }

    return prepared.map((c) => this.applyChange(c, true));
  }

  async runAutonomousCycle(
    task = '',
    provider?: string,
    maxIterations = 2,
    approvedWrite = false,
    approvedExec = false
  ) {
    if (!(approvedWrite && approvedExec)) {
      throw new Error(
        'El ciclo autónomo requiere aprobación explícita de ejecución y escritura.'
      );
    }

    const tools = new AgentTools(this.workspaceRoot);
    const steps: Array<Record<string, unknown>> = [];
    const applied: Array<{
      modified: string;
      backup: string | null;
      action: string;
    }> = [];

    if (task.trim()) {
      const proposal = await this.proposeChanges(task, provider);
      steps.push({
        stage: 'propose',
        summary: proposal.summary,
        changes_count: proposal.changes.length,
      });
      if (proposal.changes.length > 0) {
        const batch = this.applyAllChanges(proposal.changes, true);
        applied.push(...batch);
        steps.push({ stage: 'apply_proposal', applied: batch.length });
      }
    }

    let testResult = await tools.runTests(true);
    steps.push({
      stage: 'tests',
      iteration: 0,
      ok: testResult.ok,
      returncode: testResult.returncode,
    });

    let iteration = 0;
    while (!testResult.ok && iteration < maxIterations) {
      iteration += 1;
      const errorBlob = `${testResult.stdout}\n${testResult.stderr}`.trim();
      const diagnosis = await this.diagnoseAndFix(errorBlob, task, provider);
      steps.push({
        stage: 'diagnose',
        iteration,
        summary: diagnosis.summary,
        changes_count: diagnosis.changes.length,
      });
      if (diagnosis.changes.length === 0) break;

      const batch = this.applyAllChanges(diagnosis.changes, true);
      applied.push(...batch);
      steps.push({ stage: 'apply_fix', iteration, applied: batch.length });

      testResult = await tools.runTests(true);
      steps.push({
        stage: 'tests',
        iteration,
        ok: testResult.ok,
        returncode: testResult.returncode,
      });
    }

    return {
      ok: testResult.ok,
      steps,
      applied,
      final_tests: testResult,
    };
  }
}
