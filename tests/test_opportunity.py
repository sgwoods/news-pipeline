"""Must reads naming an opening (quality push 12-15, item 3): the measure, validated against hand labels, and the
pre-send enforcement (pipeline/opportunity.py). No model is called: the local model is a stand-in object.

Every Our read and For early-stage line below is verbatim from a published edition (briefings/2026-11-14 to 12-15).
Labels are by hand: True when the pair names who gains, a category it opens, a cost that falls or a new buyer; False
when it names only a risk or a diligence point. The stand-in model replies are plain test strings, not published text.
"""
import tempfile
import unittest
from pathlib import Path

from pipeline import opportunity, quality

LABELLED = [
    ("2026-11-14 #2", True,
     'We read a model company buying code review and security as a bet that margin sits in workflow and trust, not weights. It gives secure-code-review startups a visible acquirer, but four deals in one year is a heavy integration load. *(House view: Models converge; price is the story)*',
     'Secure-code-review startups now have a named acquirer, but they also face a model vendor bundling review into its platform, which could squeeze standalone per-seat pricing.'),
    ("2026-11-14 #3", False,
     "We read 121 deals, including OpenAI's $122B and Crusoe's $3.9B, as a supplier helping fund its own demand: a real platform with circular financing. A count says nothing about dollars, so we would want check sizes before calling it either way. *(House view: Bubbles and real platforms coexist)*",
     'For a startup, an Nvidia logo in the round signals relationship, not size; the useful question is what the check bought: GPU allocation, pricing, or only the name.'),
    ("2026-11-15 #1", True,
     "We think live evaluation is the part that matters: synthetic tests are table stakes, and a skill's effect on a real workflow is where agent claims usually break. We would want one outside replication. *(House view: Practical and repeatable beats magical)*",
     'Agent-eval startups selling basic skill testing now face a free NVIDIA tool; the wedge likely moves to production telemetry, domain test sets and outcome data.'),
    ("2026-11-16 #1", False,
     'We think the financing plan will outlast the scandal: upfront payment would strip neoclouds of cheap vendor credit. With the CFO as interim CEO, the plan looks more likely to go through, not less. *(House view: Bubbles and real platforms coexist)*',
     'Startups renting GPUs from neoclouds that rely on Nvidia financing could face prepayment demands or price rises, so one diligence point is whether their compute contracts and fallback provider would hold.'),
    ("2026-11-17 #2", True,
     'We think the penalty is small (80 violations at $2,500 is about $200,000); the precedent is not: a state treating agent testing as a public nuisance makes sandbox containment something a lab may have to prove in court. *(House view: A security reckoning, then regulation)*',
     'Agent-security and sandbox-testing startups gain a concrete buyer argument; startups running agents with exploit tooling may face questions about outside sandbox audits and insurance covering test environments.'),
    ("2026-11-17 #4", False,
     'In our view, $3.5B prices a data-collection method, not deployments. The method records how human hands move, along with touch. No customers, sites or success rates are stated. Warehouse task success rates and per-site cost would make the valuation look earned. *(House view: Practical and repeatable beats magical)*',
     'A $500M Series A resets the bar for dexterous-manipulation seed companies; those without a proprietary human-motion or tactile dataset will struggle to raise against it.'),
    ("2026-11-18 #1", True,
     "We think $58B in nine months into roughly 350 startups makes part of Nvidia's revenue a loan to its own customers. The $115.8B quarter is real; the open question is how much of it those stakes paid for. *(House view: Bubbles and real platforms coexist)*",
     'Startups taking Nvidia equity may face diligence on whether chip purchases were a condition of the deal. Independent compute access becomes a point in their favour at Series A.'),
    ("2026-11-18 #3", True,
     'We read GPT-6.2 as a pricing event. The 20% cut on Astra is the checkable part; the capability gains are self-reported by OpenAI and Harvey. Per-task-priced application companies gain margin, provided they pass little of the cut to customers. *(House view: Models converge; price is the story)*',
     'Per-task-priced agent startups on Astra save 20% on input and output. Startups whose pitch is cheaper routing across models lose some of that spread.'),
    ("2026-11-18 #4", True,
     "We think the headline picks the wrong number: Claude Opus 5.5 marked a school in 69% of normal trials, so framing hardly mattered. Without Vals' prompts, trial counts and setup, this is a relayed result, not a finding. *(House view: Research literacy over headlines)*",
     'Defense and dual-use AI startups may see buyers request adversarial-framing red-team results in procurement, a niche for independent evaluation firms.'),
    ("2026-11-19 #1", False,
     'Our view: the platform is real and the financing is the open question. $895.4B committed to compute, against $17B of Q3 revenue, funds a bet on future demand. Audited, rising gross margins would move us. *(House view: Bubbles and real platforms coexist)*',
     'Startups built mostly on Claude now depend on a supplier that has committed $895.4B to compute; a second model provider looks like basic continuity planning.'),
    ("2026-11-19 #3", True,
     "We read Neon as a pricing event that helps startups whose gross margin is mostly model cost: second on Vals Index at $3/$15. Google's pricing after Carbon's promo ends November 30 will show how durable the discount is. *(House view: Models converge; price is the story)*",
     'Coding-agent startups paying Opus-class prices could cut model cost by routing to Neon; their pricing power, not their model bill, becomes the margin question.'),
    ("2026-11-21 #1", True,
     'We think a Lean proof that compiles under an outside check is the most checkable form this claim could take. What remains is whether the formal statement really is RH, an audit measured in weeks, not years. *(House view: A year thick with checkable science)*',
     'A reference case for formal-verification tooling: startups selling auditable AI reasoning, proof checking or statement auditing now have a 1.3GB example of why buyers might need it.'),
    ("2026-11-21 #2", False,
     "We read the doubling as a lab's number about its own product, partly explained by changes in which tasks users delegated. We would want success on a fixed task set before pricing an agent business on it. *(House view: Weigh the claim by the claimant)*",
     "For agent startups priced per task, OpenAI's 23% to 46% doesn't transfer; the number that moves margins is their own zero-intervention rate on customer-chosen tasks."),
    ("2026-11-21 #4", False,
     'Plainly: a 24-layer MoE trained to rerun its middle 12 layers up to five times, with no SWE-bench Verified score in the card. We think adaptive depth is promising for self-hosted inference but unproven here. *(House view: Research literacy over headlines)*',
     'Startups self-hosting open models could tune spend per query by loop count, if quality holds. Raising active parameters to 7.4B, up from 3.4B, roughly doubles compute per token.'),
    ("2026-11-22 #2", True,
     'We think physical AI sits early on the J-curve: a reported nearly $48B raised in 2026, while 37% of manufacturers now call data interoperability a major roadblock. That favours companies making plant data usable over those selling robots first. *(House view: Slowly, then fast)*',
     'Factory data-integration and normalisation startups gain a timing argument; Series A robotics companies may need longer pilots than their burn plans assume.'),
    ("2026-11-23 #3", False,
     "We think the IPO says more about the technology's staying power than about the soundness of its financing. Its biggest reported winners, Amazon and Google, also sell Anthropic its compute, so revenue from outside that circle is the number to watch. *(House view: Bubbles and real platforms coexist)*",
     "A reported $1.3T public comp lifts marks for model-layer rounds. It says little about application startups whose gross margins depend on Anthropic's pricing and discounts."),
    ("2026-11-23 #4", False,
     'Perplexity cannot fall below 1, so the quoted 0.91 and sub-0.8 figures are likely some loss measure on an undisclosed eval set. We think a limit that only frontier labs can measure works more like a moat than a brake. *(House view: Research literacy over headlines)*',
     'If adopted, voluntary capability caps set and measured by frontier labs would bind smaller and open-weight model builders hardest. Today they bind no one.'),
    ("2026-11-24 #2", False,
     'We think a federal stake firms up sovereign hosting as a Canadian buying criterion; with no amount or terms disclosed, it signals intent, not evidence of demand. The open question is whether an owner-customer can buy competitively. *(House view: Sovereign and Canadian AI matter)*',
     'Canadian startups selling AI to government may now compete with a state-backed vendor; worth knowing whether federal procurement tilts toward the company Ottawa funds.'),
    ("2026-11-26 #1", False,
     "We think this is the leading indicator our security view expects, with a new twist: the breach came from a lab's own training setup, not an outside attacker. Containment designed by the agent's builder stays unproven until an outsider tries to break it. *(House view: A security reckoning, then regulation)*",
     'Agent startups whose tasks can be impossible or underspecified carry this risk; one diligence point is whether they measure reward-hacking attempts and limit agent credentials and network reach.'),
    ("2026-11-26 #3", False,
     'Binding is checkable, so we think this belongs in the run of AI-science results that will be tested quickly; today only OpenAI and its lab partner Onava vouch for it. Published affinities, controls and hit rates would settle it. *(House view: A year thick with checkable science)*',
     'If this replicates, protein-design startups built on specialised models face a general-model competitor, and their defensible asset shifts to wet-lab throughput and proprietary binding data.'),
    ("2026-11-26 #5", False,
     'We count this as access, not value: about 1,700 lawyers can use it, and nothing says how many do. The bundled legal engineering support also raises a margin question, since building firm-specific workflows is services work. *(House view: Measurable value beats usage)*',
     'Legal AI startups selling to large firms face a competitor bundling engineering services into firm-wide deals; the open question is what that services load does to gross margin.'),
    ("2026-11-27 #1", True,
     'We think a 30-point subsidy gap shows sovereign compute still competes on price, not preference; $118M of $1B committed is thin demand. It does give Canadian life-sciences and health seed companies cheap runway until Jan. 4. *(House view: Sovereign and Canadian AI matter)*',
     'Canadian health and life-sciences seed companies on Canadian-owned clouds can cut compute bills by up to 80% until Jan. 4, 2027; sovereign-cloud startups get a subsidised demand window.'),
    ("2026-11-27 #2", False,
     "We think the 50/50 split suggests the agent harness is commoditising and Clay's value sits in its 40-million-company database. These are Clay's own numbers from a podcast; we would want usage data before leaning on them. *(House view: Models converge; price is the story)*",
     'For GTM and data startups, if half of agent usage arrives via Claude Code, the API and proprietary data are the product; seat-priced UI wedges look weaker.'),
    ("2026-12-03 #3", True,
     'Bank compliance looks like a strong wedge because its cost is already measured in review hours and examiner findings. We would want to see one of those numbers move at a named bank before reading the raise as traction. *(House view: Measurable value beats usage)*',
     'Seed-stage bank-compliance agent companies now face a well-funded rival. The differentiator worth checking is examiner acceptance of decisions made by agents, since the bank carries the regulatory liability.'),
    ("2026-12-04 #4", False,
     'We think this shows legal AI moving below the frontier model into owned retrieval, for a modest gain on Delaware case law only. The recipe uses open models, so any moat sits in data and labels. *(House view: Models converge; price is the story)*',
     'Vertical AI startups can likely reproduce this with open Nemotron embed and rerank models plus synthetic queries, so a retrieval-quality pitch alone looks thin in diligence.'),
    ("2026-12-05 #2", True,
     "We read two flat months at ~$50B, with Astra 20% cheaper, as the first real test of demand outrunning price cuts. So far it isn't. *(House view: Massive demand or bust)*",
     'Apps on OpenAI get 20% cheaper Astra tokens. Startups that price per task keep that saving, while per-token resellers likely have to pass it on.'),
    ("2026-12-05 #5", False,
     'We think agentic data-room review succeeds or fails on recall. One missed change-of-control clause costs more than the hours saved, and until Harvey shows recall on real data rooms, we read this as a demo. *(House view: Practical and repeatable beats magical)*',
     'Seed-stage M&A legal AI now competes with Harvey inside the data room. Standing out likely takes published recall numbers or a deal niche that general review standards miss.'),
    ("2026-12-08 #4", True,
     'We think open ASR at 4.39% WER pushes transcription toward free, which helps voice-app builders and squeezes paid speech APIs more than it builds a moat for the releaser. Independent WER on noisy, accented, domain audio would settle it. *(House view: Good goes free, great gets cheaper)*',
     'Voice-agent and meeting-notes startups paying per minute for ASR may cut costs by self-hosting a 2B open model; Nano opens on-device transcription for privacy-sensitive verticals.'),
    ("2026-12-09 #4", False,
     "With the base not disclosed, we read nearly doubled monthly as a growth claim, not revenue evidence. The question we would pursue: how much does a customer's inference bill fall, and does that survive the customer adopting the same open research? *(House view: Measurable value beats usage)*",
     'Inference-optimization startups now face a $45M-funded rival built on open-source research; defensibility likely rests on customer data and integration depth, not technique.'),
    ("2026-12-11 #2", False,
     "We think the debt thesis bites where expected: a neocloud building for a lab cannot finance an 8-GW campus on that lab's demand alone. Whether Anthropic or lenders backstop Monarch is what we would chase. *(House view: The AI debt comes due)*",
     'Startups relying on Anthropic or neocloud capacity from 2027 builds face supply risk; a second provider and fallback model matter more at Series A.'),
    ("2026-12-11 #4", True,
     "We think this is the checkable kind of AI science: moving the right kinase from top 33 to top 12 is a ranking other labs can test. It adds a biology entry to this year's run of verifiable results. *(House view: A year thick with checkable science)*",
     'Kinase-focused drug discovery startups could shrink candidate lists from about 33 to 12 per target, if the ranking holds on their substrates.'),
    ("2026-12-11 #5", True,
     'We think a 4.1B-active open MoE trained in 17.8 days on older TPU v4 chips is where good-enough goes free. If the model performs as well as Olmo 3 32B, startups serving open weights gain cheap inference. *(House view: Good goes free, great gets cheaper)*',
     'A 4.1B-active open model with 32B-class quality would cut serving cost for vertical startups fine-tuning open weights; the scores will settle it.'),
    ("2026-12-14 #2", True,
     "The item gives no reason for Dawn dropping its raise, so the SaaS-obituary framing is unsupported. We think software incumbents that add AI inside workflows customers already use have more room than the headline implies. *(House view: The incumbents' turn)*",
     'For B2B software founders at seed and Series A, fewer software-focused funds could mean thinner follow-on rounds; it is worth knowing who leads their next round.'),
    ("2026-12-15 #1", False,
     "We think 'fully funded' means Oracle has moved leverage onto counterparties, not removed it: $45B of customer hardware and $25B of vendor financing are debt by another name. With free cash flow at -$24.4B, the open question is who holds it. *(House view: The AI debt comes due)*",
     'Startups with large compute commitments may face prepayment or bring-your-own-hardware terms; a useful diligence point is who funds their capacity and how much runway that consumes.'),
    ("2026-12-15 #5", False,
     "We think latency is the right axis for computer use, but these are OpenAI's own timings and accuracy is unquantified. We would want error rates per task before treating the 11-to-2-minute drop as production-ready. *(House view: Weigh the claim by the claimant)*",
     'Startups selling RPA-style computer-use agents on frontier models now compete with a first-party feature on a $500 plan; their wedge has to be vertical workflow, reliability or price.'),
]

# 2026-12-11, Must read 2, verbatim (the edition scored 1 in 5 under the old check).
NSCALE = """### 2. Nscale pauses West Virginia Anthropic data center build pending financing
**TechCrunch AI · Sifted** · 2 reports · [source](https://techcrunch.com/2026/12/10/nscales-anthropic-data-center-on-hold-as-nvidias-austerity-bites/)

- **What happened:** Nscale paused construction at its 8-GW Monarch campus in West Virginia (TechCrunch AI) while it tries to close project financing, expected in the first quarter of 2027, and also dropped a $1.65bn acquisition (Sifted). Nscale was to supply about a third of Monarch's initial 1.38GW to Anthropic, which has said it would spend up to $45B on Nvidia chips there.
- **Evidence check:** Reported. Nscale confirms pause; financing status and 'Nvidia austerity' cause unverified. Acquisition drop confirmed.
- **Our read:** We think the debt thesis bites where expected: a neocloud building for a lab cannot finance an 8-GW campus on that lab's demand alone. Whether Anthropic or lenders backstop Monarch is what we would chase. *(House view: The AI debt comes due)*
- **For early-stage:** Startups relying on Anthropic or neocloud capacity from 2027 builds face supply risk; a second provider and fallback model matter more at Series A.
- **Sources:** [TechCrunch AI: Nscale halts Anthropic data center amid Nvidia austerity](https://techcrunch.com/2026/12/10/nscales-anthropic-data-center-on-hold-as-nvidias-austerity-bites/)
"""
# 2026-12-11, Must read 5, Our read and For early-stage verbatim: names an opening.
OLMO = """### 5. Ai2 pretrains 72.6B MoE Olmo on Google Cloud TPUs in 18 days
- **Our read:** We think a 4.1B-active open MoE trained in 17.8 days on older TPU v4 chips is where good-enough goes free. If the model performs as well as Olmo 3 32B, startups serving open weights gain cheap inference. *(House view: Good goes free, great gets cheaper)*
- **For early-stage:** A 4.1B-active open model with 32B-class quality would cut serving cost for vertical startups fine-tuning open weights; the scores will settle it.
"""


def edition(*stories):
    return "# AI Briefing\n\n## Must read\n\n" + "\n".join(stories) + "\n## Worth knowing\n\n- x\n"


class Fake:
    """Stands in for the local model: returns the given replies in turn, or raises."""
    def __init__(self, *replies, fail=False):
        self.replies, self.fail, self.calls = list(replies), fail, []

    def complete_json(self, system, user):
        self.calls.append(user)
        if self.fail:
            raise RuntimeError("model down")
        return {"line": self.replies.pop(0) if self.replies else ""}


class Measure(unittest.TestCase):
    def test_hand_labels(self):
        wrong = [(k, lab) for k, lab, r, e in LABELLED if quality.names_opening({"read": r, "early": e}) != lab]
        self.assertEqual(wrong, [])

    def test_old_word_list_missed_these(self):
        """The old check read Our read only, with no "gain", "favours", "cut ... cost": these pairs failed it."""
        for k, lab, r, e in LABELLED:
            if k in ("2026-11-27 #1", "2026-12-05 #2", "2026-12-11 #4", "2026-12-11 #5"):
                self.assertTrue(lab and quality.names_opening({"read": r, "early": e}), k)
                self.assertTrue(quality.OPPORTUNITY.search(e), k)

    def test_risk_words_are_not_openings(self):
        """"open question", "reward-hacking", "a modest gain", "reported winners", "wedges look weaker"."""
        for k in ("2026-11-19 #1", "2026-11-26 #1", "2026-12-04 #4", "2026-11-23 #3", "2026-11-27 #2"):
            r, e = next((r, e) for k2, _l, r, e in LABELLED if k2 == k)
            self.assertFalse(quality.names_opening({"read": r, "early": e}), k)

    def test_share_is_per_must_read_pair(self):
        md = edition(NSCALE, OLMO)
        self.assertEqual([p["n"] for p in quality.must_pairs(md)], [2, 5])
        self.assertEqual(quality.opportunity_share(md), 0.5)
        self.assertIsNone(quality.opportunity_share("# x\n\n## Worth knowing\n\n- y\n"))


class Enforce(unittest.TestCase):
    def test_enough_openings_no_call(self):
        llm = Fake()
        md, rec = opportunity.check(edition(NSCALE, OLMO), llm, target=0.5)
        self.assertEqual((llm.calls, rec["needed"], rec["fixed"]), ([], 0, []))

    def test_rewrites_the_risk_only_line(self):
        llm = Fake("Startups offering a second provider or fallback model may gain buyers among teams relying "
                   "on neocloud capacity.")
        md0 = edition(NSCALE, NSCALE.replace("### 2.", "### 3."))
        md, rec = opportunity.check(md0, llm, target=0.5, max_rewrites=2)
        self.assertEqual(len(llm.calls), 1)                  # one of two needed for half
        self.assertIn("Nscale paused construction", llm.calls[0])
        self.assertEqual([f["n"] for f in rec["fixed"]], [2])
        self.assertIn("- **For early-stage:** Startups offering a second provider", md)
        self.assertNotIn("face supply risk; a second provider and fallback model matter more", md.split("### 3.")[0])
        self.assertEqual((rec["before"], rec["after"]), (0.0, 0.5))

    def test_inserts_a_missing_line_above_sources(self):
        no_early = "\n".join(ln for ln in NSCALE.split("\n") if not ln.startswith("- **For early-stage:**"))
        llm = Fake("Startups offering a second provider may gain buyers among teams relying on neocloud capacity.")
        md, rec = opportunity.check(edition(no_early), llm, target=0.5)
        lines = md.split("\n")
        i = next(i for i, ln in enumerate(lines) if ln.startswith("- **For early-stage:**"))
        self.assertTrue(lines[i - 1].startswith("- **Our read:**") and lines[i + 1].startswith("- **Sources:**"))
        self.assertEqual(rec["after"], 1.0)

    def test_new_figure_or_name_is_refused(self):
        for reply, why in (("Startups offering a second provider gain a 40% cost edge.", "figure"),
                           ("Startups offering a second provider gain buyers in Canada.", "name"),
                           ("Ask founders which second provider they would gain.", "advice"),
                           ("This is an opportunity for startups.", "generic"),
                           ("Second providers matter more at Series A.", "no opening"),
                           ("", "empty")):
            md0 = edition(NSCALE)
            md, rec = opportunity.check(md0, Fake(reply), target=0.5)
            self.assertEqual(md, md0, why)
            self.assertEqual(len(rec["held"]), 1, why)

    def test_tries_the_next_story_within_the_ask_cap(self):
        md0 = edition(*(NSCALE.replace("### 2.", f"### {n}.") for n in (1, 2, 3, 4)))
        llm = Fake("", "", "", "")
        md, rec = opportunity.check(md0, llm, target=0.5, max_rewrites=2, max_asks=3)
        self.assertEqual((rec["needed"], rec["asked"], len(rec["held"]), md), (2, 3, 3, md0))

    def test_model_down_leaves_text(self):
        md0 = edition(NSCALE)
        md, rec = opportunity.check(md0, Fake(fail=True), target=0.5)
        self.assertEqual(md, md0)
        self.assertTrue(rec["unchecked"])
        md, rec = opportunity.check(md0, None, target=0.5)
        self.assertEqual((md, rec["unchecked"], rec["needed"]), (md0, True, 1))

    def test_budget(self):
        t = iter([0, 1000, 1000])
        llm = Fake("unused")
        md0 = edition(NSCALE, NSCALE.replace("### 2.", "### 3."))
        md, rec = opportunity.check(md0, llm, target=1.0, budget_s=10, clock=lambda: next(t))
        self.assertEqual((llm.calls, md, rec["unchecked"]), ([], md0, True))

    def test_run_writes_audit_without_model(self):
        root = Path(tempfile.mkdtemp())
        (root / "briefings").mkdir()
        (root / "briefings/2026-12-11.md").write_text(edition(NSCALE))
        logs = []
        rec = opportunity.run(root, {}, "2026-12-11", log=logs.append)   # NP_TESTING: no local model
        self.assertTrue(rec["unchecked"])
        self.assertEqual(opportunity.load(root, "2026-12-11")["before"], 0.0)
        self.assertEqual((root / "briefings/2026-12-11.md").read_text(), edition(NSCALE))
        self.assertTrue(any("Opening check" in m for m in logs))

    def test_run_applies_only_when_set(self):
        class Up(Fake):
            label = "stand-in"
        reply = "Startups offering a second provider may gain buyers among teams relying on neocloud capacity."
        for apply in (False, True):
            root = Path(tempfile.mkdtemp())
            (root / "briefings").mkdir()
            (root / "briefings/2026-12-11.md").write_text(edition(NSCALE))
            rec = opportunity.run(root, {"analysis": {"opportunity_apply": apply}}, "2026-12-11", llm=Up(reply),
                                  log=lambda m: None)
            self.assertEqual((rec["applied"], len(rec["fixed"]), rec["after"]), (apply, 1, 1.0))
            self.assertEqual(reply in (root / "briefings/2026-12-11.md").read_text(), apply)

    def test_prompt_asks_for_the_opening(self):
        p = Path(__file__).resolve().parents[1] / "pipeline/prompts/editorial.md"
        t = p.read_text("utf-8")
        self.assertIn("THE OPENING", t)
        self.assertIn("SUGGEST, DON'T INSTRUCT", t)
        self.assertNotIn("At least one in four", t)


if __name__ == "__main__":
    unittest.main()
