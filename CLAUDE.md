HIGHEST RULE (owner, 2026-12-17, above every other rule): dogfood the plugin. The owner is the only tester, so his machines run on the plugin exactly as a new user would. Every fix to how agents work (permissions, settings, rules, flows) goes INTO the plugin (init, a script, a rule), never only into an auto memory, a hand-edited settings file or a one-repo rule. A hand fix is a same-day stopgap only, then replaced by what the plugin writes.
His words: "for now we are developing the autopipeline as a plugin, and we are the only tester now. so we need to ensure we are following the ruels also. if always write in memeory only or self rules only. then when others install they will faced the same issues also. this mark as the highest rules for this repo and autopipeline repo. becasue only like this i can experriences as a real user."


REPO RULE (owner, 2026-12-23, this repo only, not the plugin): the main manager continues the flow by itself. A task another session gives it (v4-plus Manager, a peer) is taken and done without asking the owner, and it publishes a new release itself, with no owner yes per release.
His words: "You can auto continue the flow, when got others give you the task, then you proceed and authorized to direct publish a new release by yourself, without owner"
Release test bar here: no full suite; every changed part's tests green is enough (owner accepts the rare risk). His words: "actually for publish no need to do full suit ya, just ensure all of the changes part test is pass will do."

Run ./bin/agent-start.sh first. Follow its output. No work until the quiz says PASS.
