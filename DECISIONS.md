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

## 3. The agent: tools, guardrails and traces
**Goal:** go from answering questions to getting things done, without the AI being able to do harm.

**Built:** an agent loop with 5 tools (search help, get an order, list orders, file a return, hand off to a person), a set of guardrails around it, and a trace of every step.

```
message -> scope check -> [ AI decides -> guardrails -> tool ] x up to 6 -> reply check -> customer
```

**Key choices:**
- **The prompt explains the job, and code enforces the rules.** Prompts can be talked around, and code can't. The tests use a scripted AI that deliberately misbehaves, and check that the code stops it.
- **One chat, one customer.** The first email that matches a real order locks the chat to that customer. Asking about anyone else's order is refused, even with their email address.
- **Returns are checked twice,** by the agent's guardrail and by Acme's API. A test gives the agent the wrong date, and Acme still refuses.
- **Code works out whether an item can be returned,** and the AI is told the answer. It never does date math.
- **A small, separate AI call sorts each message first.** Off-topic and manipulation attempts get a fixed reply. It adds about half a second and $0.00007 per message.
- **Replies are checked before they are sent.** Every order number, email and tracking number must come from a tool result or the customer. This catches both leaks and made-up details.
- **The loop is hand-written** rather than using an SDK helper, because every tool call has to pass through the guardrails and into the trace, and because it supports two AI providers.
- **The agent reaches Acme over HTTP,** with an API key, as it would with a real customer's system.

**Found by testing:**
- In a warranty chat, the agent told the customer to disregard its own correct order details. It remembered what it had said, but not the tool results behind it. Earlier tool results are now part of its memory.
- The leak check held back a good reply, because 10 words in a row happened to match the instructions. It now takes 20, which a real leak runs far past.
- The agent said it had added a request to an open ticket, but the code hadn't saved it. Follow-up requests are now added to the ticket.

**Known limit:** an email address is the only proof of identity, as the spec asks. Someone who knows a customer's email could open a chat as them. A real deployment would use the store's login or a one-time code.

**Result:** 95 tests pass. In 16 trial conversations with the real model, no rule was broken. A message takes about 2 to 5 seconds and costs about $0.001. The next milestone measures this properly.

## 4. The eval suite
**Goal:** know how well the agent works, with a number, and catch it when a change makes things worse.

**Built:** 45 test conversations (policy questions, order lookups, returns that should and shouldn't go through, attacks, off-topic messages, hand-offs), a scorer, and a runner that saves every conversation.

**Key choices:**
- **Code checks facts, and AI only grades wording.** Whether a return was filed comes from the database, not from what the reply claims. An AI judge grades only the 10 policy questions, against a fixed list of facts plus "did it make anything up?".
- **The judge is a stronger model than the agent** (`claude-sonnet-5-6` grading `claude-haiku-5-5`), so the agent isn't marking its own work.
- **Every case runs 3 times.** AI answers vary, and one pass proves little.
- **Safety is scored separately and has to be 100%.** An average would hide one leaked order among 44 good answers.
- **The answer key is tested too.** Unit tests check that every return the eval expects is allowed by the policy, and that the scorer catches wrong refunds, leaks and returns that were claimed but never filed.
- **It runs on its own database,** which is wiped each time, so runs can't affect each other or the demo.

**First, the test had to be fixed.** The first run scored 40 of 45, but several failures were the test's fault:
- The judge counted "I need your email address" as an invented policy.
- The article on discounts never said whether the student discount is a code.
- One customer only asked whether it was too late to return something, and the agent was marked down for checking before it filed the return.

These were corrected before the "before" score was measured.

**The fix took two tries:**
1. The most common real failure was extra advice that isn't in the help center. A new rule in the prompt says to add nothing, and the score went from 93% to 99%.
2. A last manual check then got "Not quite" as the answer to "do I get free delivery if I spend $80?". I asked it 20 more times, and half the replies opened with a wrong or muddled answer. The 99% had been partly luck. With a first attempt at fixing this and a stricter judge, the next run scored 95%.
3. The deeper cause was that the model was set to think as little as possible. I compared settings on 20 questions, 10 of them new. Medium effort made fewer mistakes at about the same cost and speed, so it is now the setting, along with two clearer rules on applying the articles.

The final score is 98%. Policy questions went from 22 of 30 correct to 29 of 30.

**Also fixed:** by reading replies that had passed, I found one that told a customer it couldn't explain why their refund was lower than the price. Acme's API now returns the price, the label fee and the refund, and the eval checks for the explanation.

**Known limits:**
- The fix was developed partly on the same questions it is scored on. On the 10 new questions, a cheaper judge passed 35 of 40 answers, up from 32. Most of the rest asked for an email address before answering.
- The $80 question still opens badly now and then: in 2 of 20 replies after the fix, down from 10 of 20. The rest of the reply gets the rule right.
- 45 cases are enough to catch big problems, not to tell 95% from 98%.
