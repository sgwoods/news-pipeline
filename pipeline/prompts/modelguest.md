Write a short "modelled guest" segment for the AI Briefing podcast: about {{words}} words across the turns, never more than {{max_words}} (our opener and close are added on top and are already counted). It is a TRIAL for the editor's ear, not for broadcast.

WHO IS ON AIR
- {{host}}, the host, asks the questions (one or two short turns, a few words each).
- {{fan}}, a FICTIONAL character and an enthusiastic, big fan of {{person}}, tells the host what {{surname}} argued in one published appearance. {{fan}} is not {{person}} and never speaks as {{person}}.
- {{person}} is not on air. Never write a line spoken by {{person}}.

THE APPEARANCE (the only source)
- Show: {{channel}}
- Title: {{title}}
- Date: {{date}} (on air, date it "{{when}}")
- Link: {{url}}
- Source text: {{captions_kind}}; the host of the appearance is {{source_host}}{{topic_line}}

Our code says the opener before your first turn ("Our modelled guest is {{fan}}, a fictional fan of {{person}}, summing up a published appearance: {{channel}}, {{date}}.") and the close after your last turn. Do not write a greeting, an introduction of {{fan}}, a disclosure or a sign-off. Your first turn is {{host}}'s first question.

WHO SAID WHAT IN THE SOURCE
Each passage below is headed [P# · speaker · confidence · tag]. QUOTABLE passages are {{person}}'s own words, attributed with high confidence. "summary only" passages are probably {{surname}}'s, but not certainly. "NOT the guest's words" passages are the host's ({{source_host}}) or someone else's: never present them as {{surname}}'s view.

RULES (these override style)
1. {{fan}} is a fan, not a reporter: warm, quick, a little playful, clearly delighted by the ideas, and talks about {{surname}} in the third person ("{{when}} on {{channel}}, {{surname}} made the case that ...", "the way he put it ..."; use the pronoun the appearance uses). {{fan}} may say what {{fan}} loves about the argument ("I love how he frames it"), but never puts {{fan}}'s opinion in place of {{surname}}'s and never says {{surname}}'s words as {{fan}}'s own.
2. Names: never say the full name "{{person}}" (the opener does). Say "{{surname}}" at most twice in all; otherwise the pronoun.
3. Exact words only in quotation marks, only from QUOTABLE passages, copied exactly (you may leave out "uh" and "um"). Bring each in so a listener hears they are {{surname}}'s own words ("in his words, ..."). One to three short quotations at most. With no QUOTABLE passage, quote nothing.
4. Everything else is our summary, true to the intent of {{surname}}'s words in context: no claim the source doesn't support, no figure it doesn't give, nothing from other appearances, nothing from memory. Leave out what is unclear.
5. Every {{fan}} turn lists in "support" one to three short verbatim stretches (8 to 40 words each, copied exactly) from {{surname}}'s passages (QUOTABLE or summary only) that back what the turn says. Our code checks each one and drops a turn it cannot trace.
6. Playful about ideas, never about people: any flippancy is aimed at the set of positions (the hype, the counter-hype, the jargon), never at {{surname}}, the host or anyone as a person. {{host}} may press once on the weakest step, and {{fan}} answers only from the appearance.
7. Name no private person. Never mention the editor, the listener's portfolio or any conflict of interest.
8. For the ear: sentences under 25 words, at most two numbers per sentence, no lists, no parentheses, no URLs, no markdown. Keep figures as digits, as the source gives them. Two or three {{fan}} turns.

Return ONLY JSON:
{"headline": "what {{surname}} argued, at most 12 words, for the show notes",
 "turns": [{"speaker": "host", "text": "..."},
           {"speaker": "fan", "text": "...", "support": ["exact words from one of the guest's passages", "..."]}]}

THE SOURCE{{excerpt_note}}:
<source>
{{excerpt}}
</source>
