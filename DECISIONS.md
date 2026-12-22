# How SupportPilot was built

SupportPilot is being built in milestones, each ending with working software and passing tests. Below, each one gets the goal, what was built, the choices that mattered, and the result.

---

## 1. The customer: Acme's data and API
**Goal:** a realistic company to deploy an agent into, before writing any agent.

**Built:** a generator for Acme's help center, customers and orders, and a separate internal API with its own key, tables and policy checks.

**Key choices:**
- **One source for policy.** The return window, fees and exclusions live in `backend/app/acme/policy.py`. The help articles are generated from it and the API enforces it, so what the agent reads and what the system allows can't drift apart.
- **Acme is kept separate** (`backend/app/acme/`), as a real customer's system would be. The agent will only reach its data through the API.
- **Dates are stored as "days ago"** and turned into real dates when loaded. Otherwise every order in the live demo would pass the 30-day return window within a month.
- **The return window starts at delivery**, not at purchase, and day 30 still counts. The spec only said "30 days".
- **A wrong email and a made-up order number get the same "not found" reply**, so nobody can probe for which orders exist.
- **The database allows one return per item**, so two requests at the same moment can't both succeed.
- **No API key configured means nobody gets in**, rather than everybody.
- **Money is stored in whole cents**, to avoid rounding errors in refunds.
- **Default model is `claude-haiku-5-5`**, through the same provider-agnostic module as DocExtract. Small and cheap fits high-volume support.

**Result:** the full stack runs with one command, on Postgres, with 52 tests and no paid calls.

## 2. Help-center search and cited answers
**Goal:** answer policy questions from Acme's own articles, and show where each answer came from.

**Built:** articles are split into chunks, turned into vectors by a small local model, and stored in Postgres with pgvector. A question pulls the 4 closest chunks, and Claude answers from those only. There is a command-line chat to try it.

**Key choices:**
- **Embeddings run locally** (`bge-small-en-v1.5`), so search is free and needs no second API key.
- **Citations are checked in code.** The model cites article titles, and any title it wasn't shown is removed. A prompt alone can't guarantee that.
- **Search is measured separately from the AI.** When an answer is wrong, this shows whether search or the model is to blame.
- **No vector index.** With 40 chunks, comparing against all of them is instant and exact. An index pays off at many thousands.
- **Kept the simpler query format.** The model's authors suggest a prefix on each query. It put the right article first more often (29 of 40, up from 23) but in the top 4 slightly less often (37, down from 38). The model reads all 4, so top 4 is what counts.
- **Every article currently fits in one chunk.** Splitting with overlap is built and tested for longer articles, but this help center doesn't need it yet.

**Found by testing:** the winter-boot sizing article was unclear for half sizes, and the AI recommended a size 10 to someone who wears a 9.5. The article now says to order an 11, and so does the AI.

**Known limit:** "I want to send my jacket back" misses the article on starting a return, because they share almost no wording. Searching for "how to return an item" finds it. In the next milestone the agent writes its own search queries, which should close this gap.

**Result:** the right article is in the top 4 for 38 of 40 questions. Answers take 1 to 3 seconds and cost about $0.0003 each.
