# ClawBID — a shared bid-writing workspace for humans and AI agents

[Watch the 42-second demo](docs/assets/readme/workspace-handoff.mp4?raw=true) · [Download the Word file from the demo](docs/assets/readme/clawbid-workspace-reviewed.docx?raw=true) · [Run the local example](#run-locally) · [简体中文](README.md)

ClawBID is an open-source AI bid / tender / proposal document workspace. It connects tender text, technical requirements and scoring criteria, editable outlines, section writing, and Word delivery in one project. People use the GUI; external agents read and write the same project through a versioned API.

> This page introduces the ClawBID Workspace preview. The default branch contains the early GoodAI code. An earlier ClawBID source snapshot is available [here](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/tree/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb).

![A review note saved in the ClawBID workspace appears below the editable table in the exported Word file](docs/assets/readme/workspace-word-hero.png)

The workspace and Word file show the same synthetic maintenance project and the same review note.

## Why this workspace

- **Shared project data:** GUI and Agent API work with project sources, specifications, outlines, sections and exports. People can inspect and edit the resulting project.
- **Two places to run AI:** Workspace mode uses an external agent's own reasoning and tools; Engine mode uses the model configured in ClawBID.
- **Structured writing and delivery:** review requirements, edit a multilevel outline, generate one section or the full document, revise sections, and export editable Word or Markdown.

## The complete workflow

| Stage | What happens |
|---|---|
| Source and requirements | Extract text from text-based PDF / DOCX, then review technical requirements and scoring criteria |
| Outline | Add, edit and remove multilevel outline nodes and writing guides |
| Writing | Generate per section or across the outline, inspect tasks, revise content and reopen saved projects |
| Customization | Configure extraction / outline / section prompts and outline templates |
| Delivery | Preview content, configure cover / TOC field / page settings, export Word or Markdown |

[View the outline](docs/assets/readme/outline.png) · [Download an actual eight-page synthetic Word export](docs/assets/readme/synthetic-bid-sample.docx?raw=true). This sample demonstrates format and editability, not production-ready tender content. Mermaid-to-Word requires the desktop rendering service and a trusted current Chromium; plain Web without those conditions cannot embed charts.

## GUI + Agent, one project

| Mode | AI provider | ClawBID responsibilities |
|---|---|---|
| **Workspace** | Your external agent | Source parsing/download, structured storage, validation, compilation and export; no application model key required |
| **Engine** | Your configured OpenAI-compatible service | The above, plus requirement extraction and outline / section / full-document generation |

Discover capabilities first. Stable `section_id` identifies a section; `section_code` determines display/compile order. Read `revision` before updates and handle 409 conflicts by reading again. Bulk upsert is atomic. `status-summary` and `events` help agents reread progress and operation history. Validate structure before compilation and export.

GUI edits advance existing revisions; agents must still reread content and coordinate writers during handoff. Knowledge retrieval, web search and enterprise tools can be supplied by an external agent; they are **not built-in knowledge-base or search features**.

Use the [Agent guide](docs/public/agent-guide.md), [Skill](skills/aibid-project-orchestrator/SKILL.md), and runtime `/agent/openapi.json`. Individual Claude, Codex, OpenClaw or other clients have not been independently verified.

## A verified handoff

[Watch the 42-second Workspace demo](docs/assets/readme/workspace-handoff.mp4?raw=true) · [Download the Word file exported in the recording](docs/assets/readme/clawbid-workspace-reviewed.docx?raw=true).

In an isolated test without an application model key or cloud call, a script wrote synthetic sections over HTTP; a real browser opened a section, saved a human-review note, and downloaded Word directly. API readback included the note and revision advanced from 1 to 2; extracted DOCX text retained it. This is a test-driven HTTP protocol demonstration, **not** validation of a specific agent client.

[Human-reviewed Word](docs/assets/readme/workspace-human-reviewed.docx?raw=true) · [Sanitized results](docs/assets/readme/workspace-handoff-evidence.json) · [API-to-GUI](docs/assets/readme/workspace-agent-to-gui.png) · [Human-review GUI](docs/assets/readme/workspace-gui-human-review.png) · [GUI export](docs/assets/readme/workspace-gui-word-export.png).

## Run locally

The [earlier public source preview](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/tree/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb) runs on Python 3.12. From that source directory:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8000 and try a mock project before configuring a model.

## Compatibility, costs and limits

| Topic | Current scope |
|---|---|
| Models | Bring your own OpenAI-compatible base URL, key and model name; protocol configurability is not verification of every provider |
| Input | Text-based PDF / DOCX. No built-in OCR. Legacy DOC depends on Windows Word COM |
| Output | Editable Word titles/tables/text; cover, TOC field, page numbers and page settings. TOC may need field refresh in Word |
| Platforms | Local Web plus Electron/PyWebView source. macOS local synthetic GUI/API/Word flow checked; real Windows use remains unverified |
| Real model quality | End-to-end cloud-model output remains unverified; mock demos do not establish generation quality |
| License / cost | Apache-2.0 for project-owned code; see NOTICE for third parties. No bundled model quota; users pay their model/agent/hardware/deployment costs |

Projects are stored locally, but cloud-model calls send relevant content to your configured provider. External agents have their own data paths. Default use is personal and local; public multi-tenant hosting is not supported. Drafts require human verification of qualifications, facts, pricing and commitments. No guaranteed award, plagiarism scan or disqualification review.

See [capabilities](docs/public/capabilities.md), [compatibility](docs/public/compatibility.md), [FAQ](docs/public/faq.md), [privacy](docs/public/privacy.md) and [limitations](docs/public/limitations.md).

## History and contributing

The project started as the public GoodAI bid generator in 2025, evolved through AIBid workflows, and now uses ClawBID for the shared human/agent workspace direction. Public history and community contributions are retained; historical performance claims are not current benchmarks. Initiated by [ImGoodBai / 古德白](https://github.com/ImGoodBai).

Next validation priorities: real-model quality/cost baselines, Windows testing, and concrete client integration examples. These are plans, not delivered support claims. [Related projects and selection questions](docs/public/related-projects.md) are based on their authors' descriptions, not comparative testing.

[Docs](docs/public/README.md) · [Architecture](docs/public/overview.md) · [Development](docs/public/development.md) · [Contribute](CONTRIBUTING.md) · [Issues](https://github.com/ImGoodBai/ClawBID/issues) · [Security](SECURITY.md) · [License](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/LICENSE) · [NOTICE](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/NOTICE) · [llms.txt](llms.txt)
