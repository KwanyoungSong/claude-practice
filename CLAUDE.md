# CLAUDE.md

Yahboom ROSMASTER R2 + Jetson Orin Nano Super security patrol robot (ROS 2 Humble). Lidar SLAM map, waypoint patrol, face recognition, alarms on an iPad web dashboard.

## Start here
- Read `docs/PROGRESS.md` first: current status, assumed values (TODO), next steps.
- Robot integration starts from `docs/NEXT_SESSION.md` (build → Phase 0 → measurements → map). The user pastes terminal output; apply it to config files and the TODO list.
- `docs/PLAN.md` holds the approved full plan (Phase 0–6).

## Working rules
- Reply and write docs in Korean.
- The dev machine (Mac) has no ROS. Code is only syntax-checked here: Python with `ast`, YAML with `yaml.safe_load`, XML with ElementTree, shell with `bash -n`. Real build and runs happen on the Jetson, by the user.
- Target ROS 2 **Humble** APIs and param names (e.g. Humble bt_navigator needs `plugin_lib_names`; BT XML uses BT.CPP v3 format).
- The robot uses Ackermann steering: never rely on in-place rotation (no Spin behavior, `use_rotate_to_heading: false`).
- Reuse the Yahboom drivers. Only write the security logic (patrol, vision, dashboard).
- Mark unmeasured values with `TODO(실측)` and list them in PROGRESS.md §3.
- Never commit face data, snapshots, event DBs or model files (`.gitignore`).
- Commit and push to `main` only when the user asks. After each piece of work, update PROGRESS.md (§1 table, §3, §7 history, base commit).
