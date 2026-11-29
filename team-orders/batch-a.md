Do these tasks ONE AFTER ANOTHER, each as its own branch and its own pull request, exactly as each task file says. Read each with: git fetch origin team-orders/cloud-1129 && git show FETCH_HEAD:team-orders/<name>.md

1. team-orders/discussion-prompt-blocks-out.md
2. team-orders/gateway-chat-backends-out.md
3. team-orders/rdagent-embedding-memory-out.md
4. team-orders/research-stage-completion-out.md

Start each task from a fresh `git checkout -B cloud/<id> origin/main` after `git fetch origin`. Finish one task fully (pull request open, `ci-ok` green, the reviewer's comment posted) before you start the next. Do not wait for a merge. If one task cannot be done, say why and go on to the next. End with one line per task: id, pull request number, check state, verdict.
