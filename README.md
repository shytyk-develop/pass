<p align="center">
  <a href="video-demo/pass-demo.mp4"><img src="docs/readme/demo.webp" alt="Pass demo: from the first message to the live site" width="100%"></a>
</p>

<p align="center">
  <sub>Recorded on localhost with a scripted agent run. <a href="video-demo/pass-demo.mp4">Full quality, with sound</a></sub>
</p>

<p align="center">
  <img src="docs/readme/banner.png" alt="Pass: change a website by asking for it" width="100%">
</p>

<p align="center">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white">
  <img alt="Claude" src="https://img.shields.io/badge/Claude-GitHub_Actions-D97757?logo=claude&logoColor=white">
  <img alt="GitHub" src="https://img.shields.io/badge/GitHub-draft_branches-181717?logo=github&logoColor=white">
  <img alt="Vercel" src="https://img.shields.io/badge/Vercel-previews-000000?logo=vercel&logoColor=white">
  <img alt="Neon" src="https://img.shields.io/badge/Neon-Postgres-00E599?logo=postgresql&logoColor=white">
</p>

# Pass

**Pass is a shared workspace where a team and its AI coding agents change a website together.**

You write what should change, the way a client would say it: *"Add a Book a table button."*
Pass works out what that means, AI agents write the code, and you get a real preview of the result.
Nothing goes live until you approve it.

No one has to open the code editor for a small change. You still see every step the agents took.

<p align="center">
  <img src="docs/readme/screen-draft.png" alt="The Pass workspace with a finished draft and its preview" width="100%">
</p>

## Who it is for

Small studios and freelancers who look after many client sites. Most client requests are small:
a new button, new opening hours, a darker header. Each one still means finding the right file,
editing it, deploying and checking. Pass turns that into a short conversation.

## How it works

<p align="center">
  <img src="docs/readme/how.png" alt="Ask, plan, code, check, ship" width="100%">
</p>

**1. You ask.** Type the change in plain words, in English or in Russian.

**2. Pass makes a plan.** It reads the site, thinks out loud for a moment, and splits the work into tasks.
If something is unclear, it asks first, with a few ready answers to pick from.

<p align="center">
  <img src="docs/readme/screen-question.png" alt="Pass asks where the Book a table button should take guests" width="100%">
</p>

**3. Agents write the code.** Each task goes to an agent. Agents work at the same time, on a separate
draft branch, so the live site is never touched. You see every step as it happens: which file was read,
what was edited, whether the build passed.

<p align="center">
  <img src="docs/readme/screen-agents.png" alt="Two agents working in parallel, each with its own steps" width="100%">
</p>

**4. You check the draft.** A real preview of the draft is built. It opens next to the live site,
so you can switch between what visitors see now and what they will see. The **Changes** tab shows the
exact lines that changed, and **Logs** shows everything the agents did.

<p align="center">
  <img src="docs/readme/screen-changes.png" alt="The Changes tab with the code diff" width="49%">
  <img src="docs/readme/screen-logs.png" alt="The Logs tab with every step of every agent" width="49%">
</p>

Not quite right? Just say so in the chat (*"make the buttons bigger"*) and the agents update the same draft.

**5. You approve, and it goes live.** One click merges the draft into the site's main branch and
deploys it. The workspace shows it as a new live version.

<p align="center">
  <img src="docs/readme/screen-live.png" alt="The change is live as version 4" width="100%">
</p>

## What happens under the hood

| Part | What it does |
|---|---|
| **Workspace** (`pass-workspace-kit/`) | The screen you see: chat, plan, agent steps, preview, changes and logs. Built with Next.js. |
| **Pass API** (`backend/`) | Takes a request, keeps its history in Postgres, and runs the work in the background. Built with FastAPI. |
| **Agent** | Claude, OpenAI's Codex or Gemini, in the site's own GitHub Actions and with the site owner's own key, which stays in the repository's secrets. One provider is enough, and you pick the model for each request. The agent's job can't write to the repository: a second job checks the changes and commits them. |
| **GitHub** | Every request gets its own draft branch. The agent's edits become commits there. |
| **Vercel** | Builds a preview of each draft branch. Approving a draft ships it to the production site. |

The workspace asks the Pass API about the request once a second and turns every event into something
on screen: a line of thought, a step under an agent, a row in the logs.

The workspace also has a **demo mode**. It plays a scripted request on a made-up café site, with no
backend and no AI behind it. The screenshots above are from demo mode, so they show every part of the
screen without spending anything on AI.

**Going back.** Deployments lists every version, down to the site as it was before Pass. Restore puts the
exact files of a version back as a new version, without the AI, so going back can be undone too. Nothing is
erased from the history on GitHub. Only files go back: a database and the settings of the hosting stay as
they are, and so do the workflow files in `.github/workflows`.

Some parts work only in demo mode for now: questions from Pass, two agents working at once and the four
checks. With the real backend, a request is handled by one agent, and only the build check runs.

## Made at

Grok Build Hackathon Vienna, December 2026, by Jan Shytyk.
