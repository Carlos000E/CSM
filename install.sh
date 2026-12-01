#!/bin/sh
# Instalador da C-Simple (csm)
# Funciona em: Termux (Android), terminal Linux do Android/Samsung (Debian/Ubuntu),
#              Linux em geral e macOS.
# Uso:  sh csm-install.sh            instala
#       sh csm-install.sh --atualizar  busca versão nova (igual a: csm update)
#       sh csm-install.sh --remover  desinstala
set -e

if [ -n "$PREFIX" ] && [ -d "$PREFIX/bin" ] && echo "$PREFIX" | grep -q "com.termux"; then
  AMB="Termux"; BIN="$PREFIX/bin"; SHELLBIN="$PREFIX/bin/sh"; SHARE="$PREFIX/share/c-simple"
else
  AMB="Linux/macOS"; BIN="${CSM_BIN:-$HOME/.local/bin}"; SHELLBIN="/bin/sh"
  SHARE="${XDG_DATA_HOME:-$HOME/.local/share}/c-simple"
fi

if [ "$1" = "--remover" ] || [ "$1" = "--uninstall" ]; then
  rm -f "$BIN/csm"; rm -rf "$SHARE"; echo "C-Simple removida."; exit 0
fi

if [ "$1" = "--atualizar" ] || [ "$1" = "--update" ]; then
  [ -x "$BIN/csm" ] || { echo "C-Simple ainda não está instalada. Rode: sh $0"; exit 1; }
  shift; exec "$BIN/csm" update "$@"
fi

PY=$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)
if [ -z "$PY" ]; then
  echo "Python não encontrado. Instale primeiro:"
  if [ "$AMB" = "Termux" ]; then echo "  pkg install python"
  else echo "  sudo apt install python3     (Debian/Ubuntu)"; fi
  exit 1
fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' ||
  { echo "A C-Simple precisa de Python 3.8 ou mais novo."; exit 1; }

mkdir -p "$BIN" "$SHARE"
TMP="${TMPDIR:-/tmp}/csm.$$.pyz"
sed '1,/^__PAYLOAD__$/d' "$0" |
  "$PY" -c "import base64,sys; sys.stdout.buffer.write(base64.b64decode(sys.stdin.read()))" > "$TMP"
[ -s "$TMP" ] || { echo "Instalador corrompido (sem conteúdo)."; rm -f "$TMP"; exit 1; }
mv "$TMP" "$SHARE/csm.pyz"

# launcher: shebang do shell do próprio sistema (no Termux /usr/bin/env não existe)
cat > "$BIN/csm" <<LAUNCHER
#!$SHELLBIN
exec "$PY" "$SHARE/csm.pyz" "\$@"
LAUNCHER
chmod +x "$BIN/csm"

echo "C-Simple instalada ($AMB)."
"$BIN/csm" --version
case ":$PATH:" in
  *":$BIN:"*) echo "Teste:  csm -e 'print(mean([1,2,3,4]))'" ;;
  *) echo
     echo "Falta só colocar $BIN no PATH. Rode:"
     echo "  echo 'export PATH=\"$BIN:\$PATH\"' >> ~/.bashrc && . ~/.bashrc" ;;
esac
exit 0
