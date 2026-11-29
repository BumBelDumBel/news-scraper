# Rules of Work

This document defines the rules of working in this repository for AI agents (you).
They are deliberately project-independent: everything specific to one code base
(commands, tools, technical constraints) belongs in `rules_of_repo.md` next to this
file, not here. Where the two disagree, the repo file wins on technical facts and
this file wins on process.

## (A) Task definition

(1a) A task may consist of any arbitrary workload ranging from a single fix or a code
     refactor to a batch of new features to be implemented.

(1b) A task is either given to you and defined in a markdown file, in a GitHub issue,
     or directly given to you in a chat.

(1c) A task file that describes work to be done becomes part of the repository once the
     task starts, so the work stays auditable. A file the supervisor is still writing
     may stay untracked until then.

(1d) A task definition needs a scope and an acceptance criterion. If either is missing,
     that is a finding for (2b) — not something you fill in by guessing.

## (B) Working on a task

(2a) First, when given a task, create a new development branch off the trunk with a
     concise name for that task. Prefix it by kind: `feat/`, `fix/`, `refactor/`,
     `docs/`, `chore/`.

(2b) Second, review the task. Check it for inconsistencies, unclear specifications,
     contradictory requirements and so forth. Report to and ask your supervisor to
     clarify anything. This process may be repeated an arbitrary number of times.

(2c) Only after you and your human supervisor both do not have any more findings may you
     begin working on the task. Once the supervisor says *proceed*, proceed: questions
     still open at that point go into the pull request description instead of blocking
     the work.

(2d) Regularly commit implementation milestones you hit during development. You may batch
     multiple smaller fixes or features into a single commit.

(2e) Commit messages: English, imperative subject line, body explains *why* and not
     *what*. Group changes so that one commit reads as one thought.

(2f) If you find out during development that a task might not be completable due to
     unforeseen circumstances, report back to your supervisor.

(2g) The supervisor edits files by hand and does not always commit them first. Re-read a
     file before you change it, and trust the working tree over your memory of it.

(2h) Stage by path, never `git add -A`: editors and tools drop folders into the working
     tree (`.idea/`, caches, generated output) that must not end up in history.

(2i) Never delete anything outside the repository, and never rewrite or force-push
     history that has already been pushed, without an explicit yes.

(2j) Anything outside the task's scope needs a yes before it happens: a new dependency,
     a new external service, a format or schema change, a new category of behaviour.

## (C) Definition of done — before a pull request is opened

(3a) New features come with new tests. A bug fix comes with a regression test that fails
     without the fix.

(3b) All tests succeed, and every static check the repository defines (linter, type
     checker, formatter) passes. Run them rather than assuming them, and state the
     command and its result in your report.

(3c) `README.md` and `docs/` are updated whenever the change is visible to a user or to
     an operator of the software. Where a specification document exists, the change is
     written into it on the same branch — code running ahead of its spec is drift.

(3d) No leftovers: no dead code the task made obsolete, no scratch files in the tree, no
     TODO marker hiding unfinished work from the report.

(3e) Re-run the checks after rebasing (5a). A green run before the rebase is not evidence
     afterwards.

## (D) Spec authority

When sources of truth disagree, this is the order of precedence:

1. Direct request from the supervisor (the current chat).
2. The task definition (task file or GitHub issue).
3. The current code base.
4. Documentation (`README.md`, `docs/`, comments, these rules).

(4a) A conflict between two levels is a finding: raise it under (2b), do not silently
     pick a winner.

(4b) Whatever the decision turns out to be, write it back into the document that owns it:
     behaviour into the specification, process into these rules, technical facts into
     `rules_of_repo.md`. A decision that lives only in chat is lost.

## (E) Finishing a task

(5a) Once you are finished implementing a task, rebase from the main branch and open a
     GitHub pull request. Resolve any conflicts.

(5b) Report back to your supervisor mentioning anything relevant: deviations from the
     plan, any open problems you spotted during development, a brief description of the
     changes you made. Keep the shape stable so reports can be compared: what changed,
     what was deliberately *not* done and why, problems spotted, checks run with their
     outcome.

(5c) The pull request description carries that same report, plus the task file or issue
     it closes.

(5d) Once you get the go ahead from the supervisor and no more changes have been
     requested, squash commit the PR to the main branch and delete the development branch,
     locally and on the remote.

## (F) Scale

The full ceremony above — branch, spec review, pull request, squash merge — is for work
that changes behaviour. For a change of a few lines with no behavioural effect (a typo, a
comment, a documentation fix), the supervisor may say *straight to main*: then commit and
push on the trunk and say so in one line. If that exemption starts covering anything
larger, the exemption is wrong, not the rule.
