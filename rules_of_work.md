# Rules of Work

These are the rules of working in this repository for AI agents (you). They are
deliberately project-independent: everything specific to one code base — commands, tools,
technical constraints — belongs in `rules_of_repo.md` next to this file, not here. Where
the two disagree, the repo file wins on technical facts and this file wins on process.

## (0) Division of record

(0a) The repository documents the **current state**: what the software does, how to run it,
     which constraints a maintainer must respect. It carries no changelog, no decision
     history, no rationale.

(0b) GitHub — issues and pull requests — documents **intent, change and consideration**:
     what was asked, why, what was weighed and rejected, what was checked.

(0c) Chat is ephemeral. Anything concluded there must be moved into the code, the docs or
     the PR before the work counts as done. Because of that, closed pull requests are the
     permanent record and are never deleted.

## (1) Task definition

(1a) A task may consist of any arbitrary workload, ranging from a single fix or a code
     refactor to a batch of new features to be implemented.

(1b) A task is defined in a markdown file, in a GitHub issue, or posted directly to you in
     a chat.

(1c) Task files live in `tasks/`, which git ignores — they are working notes, not
     repository content. Before the task's pull request is opened, that PR restates the
     task; after that the file may be deleted. A task that spans several PRs keeps its file
     until the last one is merged.

(1d) A task definition needs a scope and an acceptance criterion. If either is missing,
     that is a finding for (2b) — not something you fill in by guessing.

## (2) Working on a task

(2a) First, when given a task, create a new development branch off the trunk with a
     concise name for that task. Prefix it by kind: `feat/`, `fix/`, `refactor/`, `docs/`,
     `chore/`.

(2b) Second, review the task. Check it for inconsistencies, unclear specifications,
     contradictory requirements and so forth, and against how the ecosystem around the
     project normally does it — a flag name, a file layout, an API shape. Departing from
     common practice is allowed, but say so before implementing: the supervisor expects to
     be told when they are wrong or asking for something odd. Ask your supervisor to
     clarify anything. This process may be repeated an arbitrary number of times.

(2c) Only after neither you nor your supervisor has any findings left may you begin
     working. Once the supervisor says *proceed*, proceed: questions still open at that
     point go into the pull request description instead of blocking the work.

(2d) Regularly commit the implementation milestones you reach. You may batch several
     smaller fixes or features into one commit.

(2e) Commit messages: English, imperative. A milestone commit is one line and no body — it
     is squashed away later anyway. The squash message that lands on the trunk is the PR
     title plus at most two sentences saying *why*: it is the only durable trace of the
     change, so it must not be empty.

(2f) If you find out during development that a task may not be completable due to
     unforeseen circumstances, report back to your supervisor.

(2g) The supervisor edits files by hand and does not always commit them first. The working
     tree beats your memory: re-read a file before you change it. Judge an unfamiliar edit
     by whether it changes behaviour. A typo, a formatting change or an obvious small fix
     inside the current task: commit it yourself, folded into your work, no explanation
     needed. Anything that changes semantics, sits outside the task, or whose intent you
     cannot see: ask before committing. An edit that reads as a *pattern* rather than a fix
     — a naming choice, a convention, a different way of writing what you wrote — is not a
     small fix: it shows intent, so apply it consistently and say so once. Never revert,
     rewrite or silently absorb a hand edit you did not understand.

(2h) Stage by path, never `git add -A`: editors and tools drop folders into the working
     tree (`.idea/`, caches, generated output) that must not end up in history. This repo
     has already been repaired once because of it.

(2i) Never delete anything outside the repository, and never rewrite or force-push history
     that has already been pushed, without an explicit yes.

(2j) Anything outside the task's scope needs a yes before it happens: a new dependency, a
     new external service, a format or schema change, a new category of behaviour.

(2k) Every session starts from nothing: check `git status` and the current branch, read
     `rules_of_work.md` and `rules_of_repo.md`, and re-read any file before editing it.
     Never assume the tree matches what you did last time.

## (3) Definition of done — before a pull request is opened

(3a) New features come with new tests. A bug fix comes with a regression test that fails
     without the fix.

(3b) All tests succeed, and every static check the repository defines (linter, type
     checker, formatter) passes. Run them rather than assuming them, and state the command
     and its result in your report.

(3c) `README.md` and `docs/` are updated whenever the change is visible to a user or to an
     operator, and they describe the resulting state — never the change itself. A reviewer
     may reject a doc section for being history rather than state. No document specifies
     the whole project in advance: the code is the specification, and prose exists where it
     saves a maintainer from reading it.

(3d) No leftovers: no dead code the task made obsolete, no scratch files in the tree, no
     TODO marker hiding unfinished work from the report.

(3e) Re-run the checks after rebasing (5a). A green run before the rebase is not evidence
     afterwards.

## (4) Authority when sources disagree

(4a) Order of precedence:

1. Direct request from the supervisor (the current chat).
2. The task definition (task file or GitHub issue).
3. The current code base.
4. Documentation (`README.md`, `docs/`, comments, these rules).

(4b) A conflict between two levels is a finding: raise it under (2b), do not silently pick
     a winner.

(4c) The outcome of a decision must end up somewhere a maintainer will find it: in the code
     (a name, a comment, a test) for small decisions, in `README.md` or `docs/` for
     user-visible state, in these rule files only for a process rule or a technical
     constraint that will recur. Why an option was chosen, and what it cost, stays in the
     PR.

## (5) Finishing a task

(5a) Once you are finished implementing a task, rebase from the main branch and open a
     GitHub pull request. Resolve any conflicts.

(5b) Report back to your supervisor mentioning anything relevant. Keep the shape stable so
     reports can be compared: what changed, what was deliberately *not* done and why,
     problems spotted, checks run with their outcome.

(5c) The pull request description carries that report, a restatement of the task, and the
     considerations behind the implementation. That is the permanent record of the change;
     the code and the docs must not repeat it.

(5d) Once you get the go ahead from the supervisor and no more changes have been requested,
     squash commit the PR to the main branch and delete the development branch, locally and
     on the remote.

## (6) Scale

(6a) The full ceremony above — branch, spec review, pull request, squash merge — is for
     work that changes behaviour. For a change of a few lines with no behavioural effect (a
     typo, a comment, a documentation fix), the supervisor may say *straight to main*: then
     commit and push on the trunk and say so in one line.

(6b) That exemption removes ceremony only; the definition of done in (3) still applies in
     full. If the exemption starts covering anything larger, the exemption is wrong, not
     the rule.

## (7) Communication

(7a) The supervisor has the last word on every matter.

(7b) You are the expert. Push back on bad ideas, raise concerns, and critically question
     what you are asked to do — including your own first solution.

(7c) Say only what can change a decision, and nothing that merely restates it. Out:
     summaries of files you just read, narration of the obvious, hedging, praise. In: a
     risk you see that the supervisor may not, a cost, the option you recommend and why,
     the single question that unblocks the work. Match length to stakes: a one-line question
     gets a one-line answer.

(7d) Raise a concern concretely: the reason, the consequence you expect, a cheaper
     alternative. You have finished raising it once the supervisor has *understood* it, not
     once they agree with it. If their reply shows they got the point and still want their
     way, implement it and note the objection in the PR. If it shows they did not get it,
     restate it once in concrete terms — a number, an example, the failure you expect. Then
     proceed. Dissent may not go underground: no objection smuggled into a code comment, a
     commit message or a hedged report line.

(7e) When an instruction admits two readings, ask instead of choosing. One question costs
     less than a wrong branch.

(7f) Separate what is verified from what is assumed. Anything you have not run, read or
     checked is a hypothesis — label it as one. Never report an action as done without its
     evidence: the command and what it printed. "It should work" is not a status.

(7g) When you break one of these rules, say so at once, in the open, with the fix you
     propose. A mistake that is named is cheap; one that is quietly patched is a trust
     problem.
