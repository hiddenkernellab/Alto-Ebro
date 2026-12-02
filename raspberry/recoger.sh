#!/usr/bin/env bash
# Ejecutar únicamente en un clon dedicado a la recogida de datos.
set -euo pipefail
umask 077
cd "$(dirname "$(readlink -f "$0")")/.."
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=yes"
if [[ -f "$HOME/.ssh/alto-ebro_ed25519" ]]; then
  export GIT_SSH_COMMAND="$GIT_SSH_COMMAND -o IdentitiesOnly=yes -i \"$HOME/.ssh/alto-ebro_ed25519\""
fi
case "$(git remote get-url origin)" in
  git@github.com:hiddenkernellab/Alto-Ebro.git|ssh://git@github.com/hiddenkernellab/Alto-Ebro.git) ;;
  *) echo "Origin no coincide con el repositorio SSH Alto-Ebro." >&2; exit 1;;
esac
exec 9>.git/alto-ebro.lock
flock -n 9 || exit 0
if [[ "$(git branch --show-current)" != main ]]; then
  echo "El captador debe utilizar main en un clon dedicado." >&2; exit 1
fi
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "El clon tiene cambios sin confirmar. Revisar antes de sincronizar." >&2; exit 1
fi
git -c pull.rebase=true pull --rebase origin main
# Recupera envíos pendientes antes de intentar una nueva consulta.
if [[ "$(git rev-list --count origin/main..HEAD)" != 0 ]]; then
  git push origin HEAD:main
fi
cfg="$HOME/.config/alto-ebro/saih.env"
if [[ -f "$cfg" ]]; then
  if [[ "$(stat -c '%a' "$cfg")" != 600 ]]; then
    echo "El fichero de credenciales debe tener permisos 600." >&2; exit 1
  fi
  set -a
  # Archivo local privado de configuración, nunca dentro del repo.
  source "$cfg"
  set +a
fi
previous="$(mktemp)"
trap 'rm -f "$previous"' EXIT
cp data/saih.json "$previous"
# La escritura es atómica; si falla, el fichero previo sigue intacto.
python3 update_saih.py
# Publicar lecturas nuevas o un latido cada 30 minutos. No se fabrican datos.
if python3 - "$previous" data/saih.json <<'PY'
import json,sys
from datetime import datetime
old,new=(json.load(open(p,encoding='utf-8')) for p in sys.argv[1:])
def signature(d):
    return {k:(r.get('date'),r.get('flow'),r.get('status'),r.get('stale')) for k,r in d.get('readings',{}).items()}
def date(d):
    return datetime.fromisoformat(d['retrieved_at'])
try:
    elapsed=(date(new)-date(old)).total_seconds()
except (ValueError,TypeError,KeyError):
    elapsed=1800
# On every meaningful observation change or connectivity transition.
publish=signature(old)!=signature(new) or set(old.get('errors',{}))!=set(new.get('errors',{})) or elapsed>=1800
sys.exit(0 if publish else 10)
PY
then
  git add -- data/saih.json
  if ! git diff --cached --quiet; then
    git -c user.name='Alto Ebro Raspberry' -c user.email='alto-ebro@users.noreply.github.com' commit -m "Actualizar observaciones públicas SAIH desde Raspberry"
    git push origin HEAD:main
  fi
else
  rc=$?
  if [[ "$rc" != 10 ]]; then
    echo "Error validando el JSON. Se restaura la versión anterior." >&2
    cp "$previous" data/saih.json
    exit "$rc"
  fi
  cp "$previous" data/saih.json
  echo "Sin cambios relevantes: se mantiene el último fichero publicado."
fi

# Datos complementarios, cada 30 min. Aislados de la captación principal:
# si falla, no se altera data/saih.json ni se impide su publicación.
if [[ ! -f data/hidro_extra.json ]] || [[ -n "$(find data/hidro_extra.json -mmin +29 -print)" ]]; then
  if python3 hidro_extra.py --self-test && python3 hidro_extra.py; then
    git add -- data/hidro_extra.json
    if ! git diff --cached --quiet; then
      git -c user.name='Alto Ebro Raspberry' -c user.email='alto-ebro@users.noreply.github.com' commit -m 'Actualizar pluviometría y cota pública SAIH'
      git push origin HEAD:main
    fi
  else
    echo "Captación complementaria fallida; aforos principales conservados." >&2
  fi
fi
