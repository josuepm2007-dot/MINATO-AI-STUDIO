#!/bin/bash
set -e
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
ICON_DEST="$HOME/.local/share/icons/minato-ai-studio.svg"
DESKTOP_DEST="$HOME/.local/share/applications/minato-ai-studio.desktop"

mkdir -p "$HOME/.local/share/icons" "$HOME/.local/share/applications"
cp "$APP_DIR/packaging/minato-icon.svg" "$ICON_DEST"

cat > "$DESKTOP_DEST" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MINATO AI STUDIO
Comment=Entorno de IA multi-proveedor y agente de programación
Exec="$APP_DIR/start-minato-ai.sh"
Icon=$ICON_DEST
Path=$APP_DIR
Terminal=false
Categories=Development;IDE;Utility;
StartupNotify=true
EOF

chmod +x "$DESKTOP_DEST" "$APP_DIR/start-minato-ai.sh"
echo "Lanzador instalado en: $DESKTOP_DEST"
