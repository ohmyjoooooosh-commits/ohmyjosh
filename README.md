# ohmyjosh

Personal workspace and reusable AI agent skills repository by OhMyJosh.

## Skills

A dedicated catalog of standalone, Agent Skills–compatible workflows stored under `skills/`.

| Skill | Category | Description | Path |
| --- | --- | --- | --- |
| `first-principles` | Thinking & Product | 用第一性原理拆解复杂问题：区分基本事实、未验证假设、真实目标与现实约束，诊断表面补丁并从零推导新路径 | [`skills/first-principles/SKILL.md`](skills/first-principles/SKILL.md) |
| `proxy-vps-diagnose` | Networking & Ops | 基于第一性原理的代理（机场/客户端）与自建 VPS 网络故障交互式排查 | [`skills/proxy-vps-diagnose/SKILL.md`](skills/proxy-vps-diagnose/SKILL.md) |

### Directory Structure

```text
skills/
├── first-principles/
│   └── SKILL.md
└── proxy-vps-diagnose/
    └── SKILL.md
```

## Installation

### Using `skills` CLI

Install all skills or a specific skill:

```bash
npx skills add ohmyjoooooosh-commits/ohmyjosh
# or install a single skill
npx skills add ohmyjoooooosh-commits/ohmyjosh --skill first-principles
```

### Manual Installation

Clone this repository and copy the desired skill folder into your agent's skills directory (for example `~/.agents/skills/`):

```bash
git clone https://github.com/ohmyjoooooosh-commits/ohmyjosh.git
cp -r ohmyjosh/skills/first-principles ~/.agents/skills/
```

### Direct Prompt Usage

If you use a web chat interface without Agent Skills support, paste the body of any `skills/<skill-name>/SKILL.md` directly into your chat as instructions alongside your problem context.
