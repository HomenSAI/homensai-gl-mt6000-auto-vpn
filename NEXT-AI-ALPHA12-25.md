# Next AI: alpha12-25 security remediation handoff

**First independently review the findings AND this plan. Do not implement it blindly.** Reproduce each defect on the current source, challenge the proposed fixes, identify missing cases/new bugs, and revise the plan before coding. The owner explicitly requested this second examination.

Target package: **2.1.0-alpha12-25**, if still the next available revision. This is revision 25 of alpha12, not application alpha25. Do not edit VERSION.json merely by reading this handoff.

1. Read [the complete implementation and verification plan](docs/handoff/ALPHA12-25-SECURITY-PLAN.ru.md).
2. Use [the task register](docs/handoff/ALPHA12-25-SECURITY-TASKS.json); all tasks start NOT_STARTED, not PASS.
3. Inspect live Git/worktree/executor state. Root checkout has unrelated WIP and older version metadata; the audited integration checkout is `C:/homensai/wt/a1224-integ` (verify afresh).
4. Local audit evidence: `private/security-cross-20261113/FINAL-REVIEW-20261114.ru.md`, `CODEX-ADJUDICATION.json`, `CODEX-REVIEW.md`, `independent-v6/` and raw `runs/`.
5. Current physical science instructions/state: `private/science-repeat5-20261114/CURRENT.md`, `progress.json`, `private/ACTIVE-EXECUTOR.local.json`. Do not interrupt experiments or install a candidate into an occupied device.

## Русский

Владелец поручил подготовить следующей ИИ исправление всех подтверждённых проблем. **Перед реализацией заново проверь и находки, и сам план: в нём тоже могут быть ошибки.** Найди неподтверждённые предположения, опасные исправления, новые гонки и пропущенные случаи. Запиши результаты проверки, скорректируй план, затем работай RED → GREEN → независимый разбор → проверки конкретной сборки.

Не считай ответы Nano доказательством. Не называй все семь пунктов удалёнными уязвимостями: большинство — дефекты устойчивости восстановления с привилегированным/аварийным триггером. Для кандидата нужны исправления и собственные регрессии. Для установки, публикации и физической приёмки действуют отдельные текущие разрешения и доказательства; этот файл не является новой командой выполнить их немедленно.

Полный порядок, семь исправлений, матрица негативных сценариев и критерии завершения находятся в плане выше. При переносе работы в другой worktree сохрани доступ к этому плану и приватным доказательствам; не публикуй приватные данные.
