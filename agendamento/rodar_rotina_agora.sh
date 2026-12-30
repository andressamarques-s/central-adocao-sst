#!/usr/bin/env bash
# Roda a rotina diária completa agora, em segundo plano (pode fechar o terminal).
# Uso:          agendamento/rodar_rotina_agora.sh
# Acompanhar:   tail -f backend/logs/rotina_$(date +%Y-%m-%d).log
# Rodando?      ps -ef | grep "manage.py" | grep -v grep
set -e
cd "$(dirname "$0")/../backend"
mkdir -p logs
if pgrep -f "^venv/bin/python manage.py (sincronizar|robo_soc|auditar)" >/dev/null; then
    echo "Já tem uma sincronização rodando:"; ps -ef | grep "manage.py" | grep -v grep; exit 1
fi
LOG="logs/rotina_$(date +%Y-%m-%d).log"
echo "===== Rotina disparada à mão em $(date '+%d/%m %H:%M') =====" >> "$LOG"
# Mesmo ambiente do cron (o robô precisa do DISPLAY do WSLg para abrir o Chrome)
export DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/$(id -u) PYTHONUNBUFFERED=1
# setsid: a rotina continua mesmo se o terminal que a disparou fechar
setsid nohup venv/bin/python manage.py sincronizar_tudo --notificar >> "$LOG" 2>&1 < /dev/null &
echo "Rotina iniciada. Log: backend/$LOG"
