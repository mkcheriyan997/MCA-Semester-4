#!/usr/bin/env bash
# READ-ONLY snapshot of LabOps state for before/after isolation comparison. Makes no changes.
# Usage: scripts/labops_check.sh > file-outside-repo.txt

echo "## containers"
for c in labops-postgres labops-redis; do docker inspect -f '{{.Name}} id={{.Id}} started={{.State.StartedAt}} restarts={{.RestartCount}} health={{.State.Health.Status}} image={{.Image}}' $c; done
echo "## networks"; docker network ls --format '{{.ID}} {{.Name}}' | sort
echo "## volumes"; docker volume ls --format '{{.Name}}' | sort
echo "## http"
for u in http://127.0.0.1/ https://127.0.0.1/ http://127.0.0.1:5000/ http://127.0.0.1:6080/; do printf '%s %s\n' "$u" "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 $u)"; done
echo "## pg/redis"
docker exec labops-postgres pg_isready -q && echo "labops-postgres pg_isready=ok"
docker exec labops-redis redis-cli ping
echo "## nginx (Host-header probes)"
printf 'http labops-server.local %s\n' "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 -H 'Host: labops-server.local' http://127.0.0.1/)"
printf 'https labops-server.local %s\n' "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 --resolve labops-server.local:443:127.0.0.1 https://labops-server.local/)"
echo "## systemd"
for u in nginx labops-web labops-worker labops-beat labops-screen-gateway ollama; do printf '%s %s %s\n' $u "$(systemctl is-active $u)" "$(systemctl show -p ActiveEnterTimestamp --value $u)"; done
echo "## ollama bind"; ss -ltnH "sport = :11434" | awk '{print $4}'
