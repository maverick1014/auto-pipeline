# machine-pool: extra machines and the allocation skill

Status: this doc only writes down the owner's words, relayed by the registered CEO (maverick-ai, pid 81535) on 2026-12-17.

## Owner words (typed 2026-12-17 in the CEO window)

- "for TM is that able to open fast deputy ? because now fast deputy all is called by main agent and also run on local laptop. which actually it can be combine into a task and pass to pc2 for run on there. it will be way more fast and can keep our resource. but this kind of server allocation setting, it should not only limited to 1 server ya, becasue some of the user did not have extra server, then some of the serve rmight have 2 - 5 server that helping it to code. so for this reosuce allocation i think need to do as a skill in order to make it able to understand. then for each of the user setting for autopipeline it should have the extra server setup. which let the agetn know what extra server is able to use. so that when the skll of distribute task the resoruces allocation wil be trigger in this case. actually this skill is just like a queuing waiter that server people to different counter."
- "for the TM manager actually also can use fast deputy to do work ya, not nesscary all need to be a indivudla agent, becasue a subagent cost lesser then a individual agent ya. as subagent also can use different worktreee right ? like the curremt main manager fast lane deputy."
- "but how he know the machine is which one and at where ?"
- "if the extra machine is set to 0, then this script need to skip those no needed thing ya."
- "i want myself laptop also follow its rules. so means my setting is only allow read only." (Point D below concerns the owner's own machine, after init-user-settings ships.)

## Rules

1. **Setting "Extra machines".** A list of 0..N machines. It replaces today's single test or full-run machine; the old value becomes a one-item list. Setup picks the machines from the runtime's list (Orca: `orca environment list`) and checks that each one is reachable. For each machine it records:
   - the name;
   - which repos exist there, and their paths (or how a repo is cloned there);
   - its size: cores, RAM and disk.
   A machine that is missing the repo is skipped, or the repo is set up there first. Work is never sent blind. The settings view shows the owner this list.
2. **Zero machines.** The allocator probes nothing remote and adds no wait and no cost. It returns local at once.
3. **Allocation ("queue waiter").** One script and a short skill. Every dispatch (main manager, task manager, merge) asks it where a job goes.
   - It checks room on every listed machine and on this one, in parallel, using the existing room rule.
   - It picks the machine with the most room.
   - If no machine has room, it answers "queue". The job then waits on the board until room appears.
   - These jobs never go remote: browser E2E, repos on the never-remote list, and anything pinned to local.
4. **Subagents first.**
   - Deputies stay in-process subagents, each with its own worktree, wherever possible.
   - To move work to another machine, send ONE session there: a task manager, or one session that carries a batch of small tasks. That session runs its deputies as subagents on that machine.
   - A task manager may launch fast-lane deputies as subagents.
   - A separate pane per small task is used only for a stated reason.
5. **The board** shows each task's machine.

## Examples (become the failing tests)

| Case | Expected |
|---|---|
| 0 machines | pick = local, no remote call at all |
| 2 machines, pc2 has the most room, the repo exists there | pick = pc2 |
| the best machine lacks the repo | skipped (or set up first), next best chosen |
| no machine has room | "queue", job waits on the board |
| browser E2E job / never-remote repo | local, never remote |
| a batch of 3 small tasks to pc2 | one session there, 3 deputies as subagents |
