#!/usr/bin/env bash
# Normal turn, interrupted turn, then a follow-up that depends on what was actually heard.
ask() {
  curl -sN -m 60 http://127.0.0.1:8080/v1/chat/completions -H 'Content-Type: application/json' \
    -d "{\"stream\":true,\"messages\":[{\"role\":\"user\",\"content\":\"$1\"}]}" | python3 -c "
import sys,json
o=''
for l in sys.stdin:
    if l.startswith('data: {'):
        c=json.loads(l[6:])['choices'][0]['delta'].get('content')
        if c: o+=c
print(o[:220])"
}
echo "1) normal";    ask "Teach me the first Omarchy shortcut."
echo "2) interrupt"; timeout 1 curl -sN http://127.0.0.1:8080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"stream":true,"messages":[{"role":"user","content":"Now explain all workspace shortcuts in detail."}]}' >/dev/null; echo "   hung up"
echo "3) follow-up"; ask "Wait, repeat the first one."
