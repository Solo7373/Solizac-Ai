# Solizac AI — investor demo script

**Length:** 6–7 minutes. **Default setup:** local demo engine, internet only for
the public-facts demo, no model download. Everything on screen is fictional and
stored in SQLite.

> **Hosted vs. local:** the public Render app creates a personal account from a
> verified email code and starts every new account with a clean workspace. It
> does not seed Joan's inbox, notes or devices, and it hides the demo scenario
> chips. Use this script on the local launcher when you want the seeded device
> walkthrough. On the hosted URL, the same consent cards still appear for any
> file, image, voice note or cloud analysis; the Trust Center starts empty and
> fills as you use it.

The optional **Gemini teacher backend** (`SOLIZAC_BACKEND=gemini` plus
`SOLIZAC_GEMINI_API_KEY`) makes the free-form chat path call the Gemini teacher
model. The deterministic planner, consent layer and citation checks still run in
front; if the model is unavailable the demo composer takes over.

## Before the room opens

1. Close memory-heavy apps. The demo needs very little RAM, but a clean laptop
   looks and feels better.
2. Double-click `run_solizac.cmd` from the repository root. For the no-sign-in
   guest flow, double-click `run_solizac_demo.cmd` instead and click **Try the
   demo — no sign-in**. For live hosted teacher replies, double-click
   `run_solizac_teacher.cmd` and enter a Gemini API key at the hidden prompt.
   All open <http://127.0.0.1:8765> in the browser. The
   site is responsive: the same URL
   works in a phone browser and a computer browser (on a phone, use the
   computer's LAN address). There is no phone-frame mockup.
   For a local sign-in, use the email code shown on the card (development shows
   it instead of sending mail), or start with `SOLIZAC_DEV_LOGIN=1` and use
   **Continue locally (dev)**. On the hosted Render URL, enter your email and use
   the code that arrives.
3. Open **Trust Center → Audit** once to confirm the trail is live, then close
   it. On a hosted account the Access tab also shows the browser microphone
   state; voice needs HTTPS, so use the Render URL for microphone demos.
4. For a clean rehearsal, use **Trust Center → Reset demo data**. This restores
   the seeded inbox, notes, calendar, memories and consent history. It never
   touches real data. This control is local-only and is hidden in production.
5. Leave the language menu on **EN** unless you are deliberately showing
   Swahili, Luganda or French.

The public-facts demo (section 5) needs internet access for Wikipedia; the rest
of the demo runs fully offline. If the laptop cannot reach Wikipedia, Solizac
falls back to a cached public answer or honestly says it could not find one.

## The one-sentence pitch

> “Solizac is a personal assistant that actually does things on your phone —
> but it cannot read a message, send a reply, place a call or open an app
> without a permission card you control, and every action leaves a local audit
> trail.”

## 0. Warm-up: just chat (15 seconds)

Before any task, type:

> Hi, how are you?

Solizac answers like a normal assistant — no permission card, no device access.
Follow with “Tell me a joke” or “Who are you?” if the room is warm. This is the
point: it should feel like a conversation before it feels like a control panel.

## 1. Open with a real ask (45 seconds)

Click the **Check messages** chip, or type:

> Check my unread messages and tell me what's urgent.

A consent card appears before anything is read:

- **Scope:** Read your messages
- **Reason:** You asked me to check your messages.
- **Buttons:** Just this once · 15 minutes · No

Say: *“It hasn't read anything yet. This is the whole product in one card.”*

Click **Just this once**.

Expected result: **3 unread messages**, including the landlord's deadline, and
the line *“Most urgent: Mr. Ssemakula. Want me to draft a reply?”* The simulated
phone also opens to the inbox so the audience can see exactly what was read;
close it to return to the summary. The grant is now used up; asking again would
require a new card.

## 2. Draft a reply, then send it (90 seconds)

Click **Reply to Amina**, or type:

> Help me reply to Amina about the denim jacket.

Approve the read request. Solizac shows the message preview and three drafts:
**Polite**, **Firm**, **Casual**.

Point out that the drafts use the real message (“45k” offer, 50k counter) and a
stored preference (“polite replies”). Click **Use this reply** on one draft.

A second permission card appears — this time for `messages.send`, with the exact
recipient and body in the preview. Say:

> “Reading and sending are separate permissions. Approving the read did not
> give it permission to send anything.”

Click **Just this once**. Then open the **Workspace** (top-left button) and
select the **Sent** tab. The message is there.

## 3. One approval for a multi-step plan (60 seconds)

Click **Plan my evening**, or type:

> Remind me to call Mama at 5pm and add a note to buy milk.

One card lists **two** scopes: calendar write and notes write. Approve once.
Solizac creates both items and reports both results. Open the **Workspace**
panel and select the **Calendar** and **Notes** tabs to show them.

## 4. Workspace actions are real UI actions (45 seconds)

- Click **Call Mama** → approve → the voice-session overlay appears and the
  call is logged in the demo workspace.
- Click **Draft a message** → approve → the message-draft panel opens for Amina.

Both actions are simulated, but they go through the same server-side tool
boundary a future browser/device bridge would implement.

## 5. Ask a public fact, then follow up and calculate (60 seconds)

Click **Ask a fact**, or type:

> Who is the president of Uganda?

No permission card — public facts like this are simple, public, and safe, so
Solizac looks them up directly (with a cache and a fail-closed fallback). It
answers:

> The current president of Uganda is Yoweri Museveni. In office since 29 January 1986.

The answer carries a source card: **Wikipedia — President of Uganda** with the
article URL, and the reply closes with a source line.

The follow-up should feel like the assistant remembers. Ask:

> How old is he?

Solizac resolves “he” from the previous public fact, reads the incumbent's birth
date, and computes the age deterministically:

> Yoweri Museveni is 82 years old (born 15 September 1944).

Ask one more:

> When did he get into power?

Solizac answers from the previous fact context — the same public source — with
the in-office-since detail and the source card again.

Try the student favourites next:

> What is KFC in full?

→ Solizac answers: **KFC stands for Kentucky Fried Chicken.** with the same kind
of source card.

> Why is the sky blue?

→ Solizac answers from Wikipedia's “Diffuse sky radiation” article with a source
card. This is not a canned demo answer: simple “why/what/how” questions with a
matching public article work the same way.

> What is 15% of 200?

→ Solizac answers automatically: **15% of 200 = 30.** (Deterministic calculation,
no device access, no model guess.)

Then ask something it cannot know:

> Do you like jazz?

→ It says plainly that it doesn't know and won't invent an answer. That honest
fallback is part of the demo, not a failure.

Say: *“Only the public question went out. Personal or private questions are
refused before any lookup happens, and unknown questions are not guessed.”*

This is the contrast that makes the assistant useful without becoming a browser:
it answers simple public facts students actually ask, follows up on the previous
subject, cites its sources and refuses to invent the rest — with no personal data
and no consent card for something that needs none.

## 6. Study help without device access (45 seconds)

Click **Explain assignment**. No permission card is needed because this only
uses the text you pasted. Solizac returns a structure for the mobile-money
essay: claim, three examples, one source.

This is the contrast to make explicit: *“Not every request needs device access.
When it doesn't, we don't ask.”*

## 7. Memory, learning and control (90 seconds)

Click **Remember a preference**, or type:

> Remember that I prefer polite replies.

Then show the learning loop. Click **Teach a rule**, or type:

> Teach me: when a customer asks for a discount, say no discounts, but delivery is free.

Then ask it to use the rule:

> Help me reply to Amina to this message: "Do you offer a discount on the denim jacket?"

The three drafts follow the rule — “Hi Amina, no discounts, but delivery is
free.” — even though no model was trained or downloaded. Ask:

> What have you learned?

It lists the taught rule from local memory. Open **Trust Center → Memory** to
show the rule with its *rule* badge, and delete it to show control.

Say: *“This is learning without a bigger model. The rule is stored locally,
retrieved when it is relevant, and applied immediately. The user can inspect
and delete it. The R&D model is trained offline; the live demo never depends on
it.”*

Memory writes and rules are local and visible. Open **Access** to show active
session grants and revoke one. Open **Audit** to show the metadata trail:
permission requested, approved, action completed, memory saved/deleted — with
no message bodies or phone numbers.

Say: *“The audit is useful to the user, not just to us. And it can be exported
or erased.”*

## 8. Language proof (30 seconds, optional)

Switch the language menu to **SW** and type:

> Angalia ujumbe wangu.

Approve, and the summary comes back in Swahili. Switch to **LG** and type:

> Nkube Mama.

Approve, and the call confirmation is in Luganda. Switch to **FR** and type:

> Vérifie mes messages.

The permission card itself is French — “Lire les messages”, “Juste cette fois” —
and the approved summary uses French dates and plural rules. French commands
also work without accents, e.g. “Verifie mes messages”. Common demo commands are
recognized natively in all three languages; scenario chips follow the selected
language and produce localized replies.

## 9. Close (30 seconds)

> “The model is the easy part to demo. The hard part is trust: scoped consent,
> server-side enforcement, revocation, and an audit trail that records metadata
> rather than your messages. That is what makes an assistant safe enough to
> give real device access to.”

## 10. Attach a document (optional, 30 seconds)

Click the paperclip in the composer and pick a text-style file (Markdown, TXT,
CSV, JSON, PDF or Word `.docx`).

- Solizac text-extracts it locally and keeps only the extracted text, for a short
  retention window, with a delete path.
- The answer is analysis only; nothing is edited, executed or written back.
- With the hosted backend selected (Gemini or the Solizac API), Solizac asks for
  explicit cloud consent before the extracted text is sent for analysis. The
  consent card scopes the provider and the file; the original bytes stay on the
  laptop.

## 11. Voice note and voice call (optional, 30 seconds)

Click the microphone icon in the composer to record a voice note. Tap it again to
stop; the clip appears in the attachment tray for review. Press send, approve the
cloud consent, and Solizac transcribes it, answers, and speaks the answer back.
Plain text chat still replies with text only.

Click the voice-wave icon to open a voice-to-voice Solizac call. Tap the call
microphone, speak, and tap again to send. Solizac transcribes the turn, replies
aloud, and waits for the next turn. The call overlay states that nothing is
recorded until the mic is tapped and shows its own transcription consent box on a
cloud backend.

## Recovery lines

| If this happens | Do this |
| --- | --- |
| A card is left pending | Click **No**, then re-ask; nothing was executed. |
| A “once” grant is used | Re-ask; a fresh card appears. This is expected. |
| The phone looks different after rehearsal | Trust Center → **Reset demo data**. |
| The page cannot reach the API | Check the server window is still running; restart `run_solizac.cmd`. |
| Ollama is unavailable | Nothing to do — the demo engine is the default and needs no model. |
| Wikipedia is unreachable | Solizac uses the cache if fresh, the stale cache if any, or honestly refuses to guess. |

## Deliberate boundaries to state if asked

- All device data and actions are simulated in SQLite; no real phone or inbox
  is connected in this prototype.
- French is supported end to end. Luganda is a curated beta for the demo intents,
  not free-form generation.
- Public-facts lookups (Wikipedia) are automatic for simple public questions,
  including president/age follow-ups and general “why/what/how” topics; personal
  or private questions are refused before any lookup, and answers are cited with
  a source card. No personal data is ever sent. English Wikipedia is the only
  knowledge source; there is no live news, weather or opinion feed. When no
  article matches, Solizac says it doesn't know rather than guessing.
- The from-scratch 2.15M-parameter model is R&D. The demo uses deterministic
  planning plus curated/local language composition so it cannot hallucinate a
  tool call on stage.
- The investor demo is currently retrieval-only: simple public questions are
  answered through Wikipedia and arithmetic runs deterministically; the trained
  dialogue model is not wired into the live demo (no local model is installed),
  so the honest fallback handles the rest of the general questions. The optional
  Gemini teacher backend (`SOLIZAC_BACKEND=gemini`) provides an active general
  chat path when its key is set and the model is reachable. It is a hosted API
  call, so it adds no model download or inference load to the laptop. On the
  Gemini path, hidden "thinking" tokens are disabled so short replies are
  complete, and well-scoped self-questions ("how many languages can you speak?",
  "what can you do?", "who are you?", "do you use the internet?") are answered
  from the curated persona layer instead of the model. The local Ollama path is
  optional and not recommended on a 4 GB laptop. The visible learning loop
  (taught rules and memories) is local and does not depend on either model.
- Nothing is uploaded and no personal data is used for training. Personal-data
  lookups such as “who is the president of my country” never leave the local
  device.
