---
name: override
description: Lift cc-reserve-usage-credits for this chat only, so work can continue past the plan limit and may be paid from usage credits. Only the user can start this, by typing /cc-reserve-usage-credits:override ("off" after it takes the override back).
argument-hint: "[off]"
disable-model-invocation: true
---

# cc-reserve-usage-credits override

The user typed this command to keep working in this chat past the usage limit, knowing the work
may be paid from usage credits. The guard's hook reads the typed command and records the
override itself; nothing you run grants it, and you must not try to grant it another way.

1. Look for a note in this turn that starts "cc-reserve-usage-credits:".
   - "override accepted": begin your reply with one line saying the override is accepted for this
     chat only, until the time the note gives, and that work may now use usage credits. If the
     note names a credit allowance, say the amount. Then carry on with what the user was doing
     before the guard stopped the chat. If it is not clear what that was, ask.
   - "override taken back", "had no override" or "nothing was lifted": tell the user that in one
     line and stop there.
   - No such note: say plainly that nothing was lifted, and why if you can tell (the guard is
     switched off, this session is billed to an API key and is not guarded, or this version of
     Claude Code is too old to tell plugins about typed commands). Do not claim an override.

While the override lasts this chat gets no wind-down message either. Other chats stay guarded. To
cap what one chat may spend after an override, the user can run
`/cc-reserve-usage-credits:setup` and set a credit allowance.
