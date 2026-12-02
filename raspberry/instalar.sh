#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
if [[ "$PWD" != "$HOME/alto-ebro-captador" ]]; then
  echo "Clonar el repositorio en $HOME/alto-ebro-captador." >&2
  exit 1
fi
if [[ "$(id -u)" == 0 ]]; then
  echo "Ejecuta con el usuario normal de la Raspberry, sin sudo." >&2
  exit 1
fi
command -v git >/dev/null
command -v python3 >/dev/null
command -v flock >/dev/null
python3 update_saih.py --self-test
python3 calibrar.py --self-test
bash -n raspberry/recoger.sh
# La primera ejecución comprueba conectividad y que se puede sincronizar.
bash raspberry/recoger.sh
install -d -m 700 "$HOME/.config/systemd/user"
install -m 644 raspberry/alto-ebro.service raspberry/alto-ebro.timer "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now alto-ebro.timer
systemctl --user list-timers alto-ebro.timer --no-pager
echo "Para arrancar automáticamente sin sesión: sudo loginctl enable-linger $(id -un)"
echo "Diagnóstico: journalctl --user -u alto-ebro.service -n 40 --no-pager"
