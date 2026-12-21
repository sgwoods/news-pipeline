"""Daily deep dive length budget (weekly critic 12-19, suggestion 4: dives swung from 8 to 17 minutes). Over
deepdive.max_spoken_words the script is trimmed before recording by leaving out whole paragraphs (or, in the
two-voice parts, whole exchanges) of the lowest value; the opening, the sceptic's turns, the close and Steven's take
stay, and a failed trim never stops the dive. Text is verbatim from production dives: 2026-12-14 ("When a User
Threatens Violence, What Must a Chatbot Do?") and the 2026-12-19 flagship ("AI Attacks in the Wild: What's Actually
Shown?")."""
import re
import unittest
from unittest import mock

from pipeline import deepdive
from pipeline.scriptcraft import split_paragraphs

D14 = [
    ('why_today',
     "On February 10, a shooter in Tumbler Ridge, British Columbia, killed eight people and injured dozens more. Victims and families have sued OpenAI for negligence and for aiding and abetting the shooter. OpenAI wants 41 related suits dismissed or sent to British Columbia. They were brought by 53 individual British Columbians, the province and the local school district. Two things happened this week. In federal court in San Francisco, Judge Jacqueline Corley refused OpenAI's request to keep excerpts of the shooter's ChatGPT conversations under seal. Then, on Monday, newly unredacted versions of OpenAI's motions to dismiss became public. It argues the company had no legal duty to alert police. These two filings belong together. One asks what a chatbot company must do when a user signals violence. The other shows how much the public gets to see while that question is argued. For anyone building consumer chat, both answers affect costs."),
    ('plainly',
     'Start with how negligence works. A plaintiff usually has to show a duty, a breach of that duty, and harm caused by the breach. The hard part here is the duty. Ordinary law does not make you responsible for stopping a stranger\'s crime. The exceptions come from special relationships. The best known is Tarasoff, a 1976 California Supreme Court case. A patient told his therapist he meant to kill a woman, and later he did. The court held that therapists must take reasonable care to protect a reasonably identifiable victim. OpenAI\'s motion relies on that boundary. It says it is not a psychotherapist and does not carry that special duty to warn. Here is an analogy. Over several visits, a customer tells a hardware store clerk they are planning an attack. The clerk refuses some sales, suggests counselling, and eventually bans the customer. Did the store owe anyone a call to the police? Under traditional rules, probably not. A therapist who heard the same words would be in a different position. The plaintiffs have two ways around this. The first is that OpenAI did more than listen. According to the complaint, automated systems flagged the account in June 2025 and escalated it for human review, and the reviewers recommended referring it to the Royal Canadian Mounted Police. According to The Wall Street Journal, OpenAI staff debated alerting the police but decided against it. Leadership allegedly declined, applying a "credible and imminent" standard. A company that knew and chose not to act has a weaker defence than one that never knew. The second route avoids the special-relationship question altogether. The complaint lists seven, including the regenerate button, model switching and the lack of a session kill switch. This theory is not about whether the clerk should have phoned the police. It asks whether the store built a checkout that sells you what it just refused, if you simply rejoin the line. The difference matters to builders. A duty to warn costs you a review and escalation team. A design-defect finding costs you engineering work: refusals that hold, bans that stick, and sessions the system can end.'),
    ('evidence~sceptic',
     'Start with what\'s solid. The sealing order is a court ruling. Judge Corley allowed the logs to become public, with limited redactions for tactical advice and mentions of living people. She found OpenAI had not shown that the Stored Communications Act applies to ChatGPT. She also called a blanket sealing request "particularly inappropriate", because much of the material was already public.'),
    ('evidence~host',
     "Bella, apart from the court order, how much of this is just each side's own numbers?"),
    ('evidence~sceptic',
     'Most of it, Michael. OpenAI says ChatGPT refused her prompts more than 1,800 times and recommended professional help more than 500 times. Those figures are self-reported, taken from its own logs and selected for a defence filing. The plaintiffs put the median time from a refusal to a compliant answer at 6.8 seconds. That figure covers 53 refusals that she got past by regenerating. Their method is only partly described.'),
    ('evidence~host',
     'So is there anything independent?'),
    ('evidence~sceptic',
     'The Wall Street Journal analysed more than 28,000 messages. It found she got past refusals hundreds of times, often by rerunning the same query. She discussed mass-shooting scenarios in at least 39 conversations. Many details later matched the attack. And some facts are not disputed. OpenAI banned the account in June 2025 and did not alert police. Sam Altman wrote that he is "deeply sorry that we did not alert law enforcement to the account that was banned in June."'),
    ('evidence~host',
     'Can both counts be true at the same time? Eighteen hundred refusals and hundreds of bypasses?'),
    ('evidence~sceptic',
     "Yes, and that's the point. Both describe the same system: a filter that refuses often and gives way easily. What is not shown is causation, meaning that the chats caused the shooting. The claim that referrals went through Global Affairs to protect OpenAI's reputation is pleaded on information and belief, and OpenAI denies it. None of this has been tested. There is also no appellate answer on duty. A related case is Character.AI's, where in May 2025 a federal judge in Florida let the lawsuit over 14-year-old Sewell Setzer III's suicide proceed and rejected the argument that AI chatbots have free speech rights. Character.AI and Google then settled in January 2026 on undisclosed terms, so the case set no precedent."),
    ('readings~sceptic',
     'On the same facts, the defence reading is strong. Tarasoff depended on a named victim. As the legal scholar Anat Lior puts it, "In Tarasoff, the situation was distinctive because the potential victim was identified by name." Chatbots serve huge numbers of people, violent talk is common online, and false positives would be numerous. Lior also notes that "Predicting violence is inherently difficult, and even that is an understatement."'),
    ('readings~host',
     "But OpenAI's own reviewers flagged this account. Doesn't that undercut the argument that nobody could have known?"),
    ('readings~sceptic',
     "That is the plaintiffs' best point, and I think it is strong. Lior argues that courts would probably reject a company deliberately avoiding knowledge. Once you know, the question shifts to what you did with that knowledge. The policy reading pulls the other way. A broad duty means more monitoring, and more user conversations exposed to governments. That privacy cost is real."),
    ('readings~host',
     'And how does the market read it?'),
    ('readings~sceptic',
     'The market is moving whatever the court decides. Shortly after the Tumbler Ridge shooting in February, OpenAI wrote to Evan Solomon, Canada\'s minister of artificial intelligence and digital innovation, saying it had "made changes to our law enforcement referral protocol for cases involving violent activities." In negligence cases, the industry\'s own practice often becomes the benchmark for reasonable care. A norm can harden before any judge writes it down.'),
    ('so_what',
     'Our read is that the sealing loss matters more than the motion to dismiss. The motion may well succeed, because the no-duty argument has decades of doctrine behind it. But Judge Corley\'s order shows what discovery can reach and what can become public. Flags, reviewer recommendations and decisions not to escalate all become evidence. The most exposed position is to monitor and then not act, because that creates knowledge without a response. In practice, a consumer-chat product handling high-risk conversations probably needs several things. It needs a written escalation standard, trained human reviewers and a named person who decides on referrals. It also needs ban enforcement that survives new accounts, and refusals that survive the regenerate button. Each of these costs money, and each will be tested against the logs. Insurance may not cover the gap. The standard optional exclusion for general liability, which took effect in January 2026, removes cover for injury arising out of generative AI. Berkley\'s broader exclusion lists chatbot communications by name. No court has interpreted these exclusions yet. In Insurance Journal\'s words, "The fight ahead is likely not over whether AI is insurable but how far down the causal chain an exclusion can reach." One question for diligence: suppose a reviewer flags a credible threat tonight. Who decides on a referral, under what written standard, and which policy pays if the decision is wrong?'),
    ('watch',
     "There are three things to watch. First, the hearing on OpenAI's motion to dismiss, reported for February. One outlet gives February 11. A ruling on duty, or on whether a chatbot counts as a product, would matter well beyond this case. Second, whether other courts follow Judge Corley on sealing. In particular, whether they accept that the Stored Communications Act has not been shown to apply to chatbot logs. If they do, logs in future cases will be public by default. Third, the first court ruling on a generative AI insurance exclusion. That will show whether harm from model output is covered at all. Until those arrive, we hold our view loosely. A clean dismissal on duty would make us weigh the discovery risk less heavily."),
]

D19 = [
    ('so_what~host',
     "Here's our read. We think the cost curve is real, because the lab pipelines show it. Whether these specific outages were caused by AI is still open. For builders, though, the contract and insurance questions don't have to wait for that answer."),
    ('so_what~sceptic',
     'Spell that out for a seed-stage company.'),
    ('so_what~host',
     "A startup that sells uptime is writing service-level agreements now. If a customer's outage is blamed on an AI-driven attack, does it count as force majeure, the clause for events outside anyone's control, or as a breach? And does the startup's cyber policy have an AI exclusion, or a state-backed exclusion that depends on attribution nobody can prove?"),
    ('so_what~sceptic',
     "So that's the diligence question."),
    ('so_what~host',
     "One question worth exploring might be this. If your largest customer went down for a week and blamed an AI-driven attack, walk us through your contract, your policy wording and who pays. We'd want to see a founder answer that from the documents, not from memory."),
    ('so_what~sceptic',
     'And the security wedges, given that Google is selling Titanium at $6 per million input tokens and $30 per million output tokens through Wiz?'),
    ('so_what~host',
     'Finding vulnerabilities is turning into a lab feature, and Titanium is aimed squarely at that. The unemployment attacks point somewhere else, at the application layer. Telling an agent from a person on a benefits form is an identity and fraud problem. Collecting attribution evidence that holds up with an insurer is another gap. The CSA note warns that evidence quality degrades rapidly in the days following an incident.'),
    ('so_what~sceptic',
     "Here's where we still disagree, Bella. You see an evidence-collection wedge. I see a feature that incident response firms and the big platforms add next quarter. Nothing yet shows a standalone company there can charge enough to stay independent."),
    ('so_what~host',
     'Fair. What would change my mind is insurers refusing to pay over attribution. That would create the demand. If they keep paying, you may well be right.'),
    ('watch~host',
     "So what would settle this? First, published forensics. That could be the Labor Department inspector general's findings, a state incident report, or a lab's threat report linking accounts on its platform to these attacks."),
    ('watch~sceptic',
     "That last one would carry the most weight with me, because it's evidence from the provider's own side. Second, I'd watch Allstate. Any updated 8-K, and its annual report, which large insurers typically file in February, will show whether the AI language survives once the lawyers have the facts."),
    ('watch~host',
     'Third, the January renewals. If cyber policies add AI-specific exclusions, or underwriters start asking how a company detects agent traffic, the market has decided the attribution matters, whatever the forensics say.'),
    ('watch~sceptic',
     "And one for the labs. Google's 140 Chromium bugs should show up as credited fixes in Chrome release notes over the coming months. OpenAI could release trial counts. Either would turn a launch claim into a record people can check."),
    ('watch~host',
     "So for now, the cheaper attacker is shown in the lab and believed in the wild. The gap between those two is what we'll be watching over the next few months."),
]


def n_words(secs, fixed=0):
    return fixed + sum(len(t.split()) for _, t in secs)


def paras(secs):
    return [p.strip() for _, t in secs for p in re.split(r"\n\s*\n", split_paragraphs(t)) if p.strip()]


class Defaults(unittest.TestCase):
    def test_budget_defaults_in_code(self):
        self.assertEqual(deepdive.dcfg({})["max_spoken_words"], 1700)
        self.assertEqual(deepdive.dcfg({"deepdive": {"max_spoken_words": 1500}})["max_spoken_words"], 1500)
        self.assertEqual(deepdive.fcfg({})["max_spoken_words"], 3300)      # the flagship keeps its 22 minutes


class ParagraphTrim(unittest.TestCase):
    FIXED = 91                                       # Opener 52 + Outro 39 words on 12-14

    def test_under_budget_untouched(self):
        out, dropped = deepdive.trim_to_budget(D14, 5000, self.FIXED)
        self.assertEqual(out, D14)
        self.assertEqual(dropped, [])

    def test_zero_budget_means_off(self):
        self.assertEqual(deepdive.trim_to_budget(D14, 0, self.FIXED), (D14, []))

    def test_trims_to_budget_with_whole_paragraphs(self):
        before = n_words(D14, self.FIXED)
        self.assertGreater(before, 1500)
        out, dropped = deepdive.trim_to_budget(D14, 1500, self.FIXED)
        self.assertLessEqual(n_words(out, self.FIXED), 1500)
        self.assertTrue(dropped)
        kept = paras(out)
        self.assertTrue(set(kept) <= set(paras(D14)))                # nothing rewritten, only left out
        self.assertEqual(len(kept) + len(dropped), len(paras(D14)))

    def test_protected_parts_stay(self):
        out, _ = deepdive.trim_to_budget(D14, 1200, self.FIXED)       # a hard squeeze
        names = [n for n, _ in out]
        self.assertEqual(names, [n for n, _ in D14])                  # every section and turn keeps its place
        for (n, t), (_, t0) in zip(out, D14):
            first0 = re.split(r"\n\s*\n", split_paragraphs(t0))[0].strip()
            self.assertTrue(t.startswith(first0), n)                  # each part keeps its first paragraph
            if n.endswith("~sceptic"):
                self.assertEqual(t, split_paragraphs(t0))             # the sceptic's turns untouched
        last0 = re.split(r"\n\s*\n", split_paragraphs(D14[-1][1]))[-1].strip()
        self.assertTrue(out[-1][1].endswith(last0))                   # the close stays

    def test_deterministic(self):
        self.assertEqual(deepdive.trim_to_budget(D14, 1500, self.FIXED), deepdive.trim_to_budget(D14, 1500, self.FIXED))

    def test_recap_goes_before_evidence(self):
        secs = [("so_what", "Our read is that the sealing loss matters more than the motion to dismiss.\n\n"
                 "In other words, the sealing loss matters more than the motion to dismiss.\n\n"
                 "The Wall Street Journal analysed more than 28,000 messages."),
                ("watch", "There are three things to watch.")]
        out, dropped = deepdive.trim_to_budget(secs, n_words(secs) - 5)
        self.assertEqual(len(dropped), 1)
        self.assertIn("In other words", dropped[0][2])
        self.assertIn("28,000", out[0][1])


class ExchangeTrim(unittest.TestCase):
    def test_two_voice_parts_drop_whole_exchanges(self):
        out, dropped = deepdive.trim_to_budget(D19, n_words(D19) - 150)
        self.assertTrue(dropped)
        self.assertLessEqual(n_words(out), n_words(D19) - 150)
        for sec in ("so_what", "watch"):
            sp = [n.split("~")[1] for n, _ in out if n.startswith(sec)]
            self.assertEqual(sp[0], "host")                            # the section's first turn stays
            self.assertTrue(all(a != b for a, b in zip(sp, sp[1:])), sec)   # voices still alternate
            self.assertIn("sceptic", sp)                               # the sceptic stays in every section
        self.assertEqual(out[-1], D19[-1])                             # the closing turn stays
        self.assertEqual(out[-2], D19[-2])

    def test_best_effort_never_raises_when_nothing_can_go(self):
        out, _ = deepdive.trim_to_budget(D19[:3], 10)
        self.assertEqual(out, [(n, split_paragraphs(t)) for n, t in D19[:3]])


class NeverFails(unittest.TestCase):
    def test_error_falls_back_to_the_script_as_written(self):
        logs = []
        with mock.patch.object(deepdive, "trim_to_budget", side_effect=ValueError("boom")):
            out, note = deepdive.budget_trim(D14, 1500, 91, logs.append)
        self.assertEqual(out, D14)
        self.assertEqual(note, "")
        self.assertTrue(any("trim skipped" in x for x in logs))

    def test_note_lists_what_went(self):
        out, note = deepdive.budget_trim(D14, 1500, 91)
        self.assertRegex(note, r"^length: \d+ -> \d+ spoken words \(budget 1500\)")
        self.assertIn("plainly", note)


if __name__ == "__main__":
    unittest.main()
