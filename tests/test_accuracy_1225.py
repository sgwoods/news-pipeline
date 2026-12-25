"""Weekly review 12-25, problems 1 and 2 (accuracy): headline and bold-lead figures held to the item's own body
(pipeline/headcheck.check_figures) and the Evidence check verdict word derived from the evidence type
(pipeline/verdicts.py, editorial.critical_line). Every story below is copied verbatim from the shipped editions
(briefings/2026-12-20 to 12-25) that the review cites; the local model is replaced by a script of answers."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import editorial, headcheck, verdicts

TERRA_1224 = "### 2. Palo Alto Networks acquires Terra Security for $550M\n**TechCrunch AI** · report · [source](https://techcrunch.com/2026/12/23/palo-alto-networks-to-acquire-terra-security-to-tackle-ai-security-threats/) · 2026-12-23\n\n- **What happened:** Palo Alto Networks announced it will acquire Israeli startup Terra Security for an undisclosed sum; Calcalist reported $550M. Terra stress-tests networks and web apps using AI agents and humans to simulate attacks.\n- **Agenda:** TechCrunch reporting a company acquisition without clear bias\n- **Evidence check:** Holds. Announced deal, reliably reported. The $550M price is Calcalist's figure, not Palo Alto's, and the deal hasn't closed.\n- **Our read:** We think security incumbents are buying offence because agent-era defences need outside attackers to prove them. Agent-plus-human attack simulation looks like a category with acquirers, not just a feature. *(House view: A security reckoning, then regulation)*\n- **For early-stage:** AI attack-simulation startups now have a visible incumbent acquirer at a reported $550M, though human-in-the-loop delivery invites gross-margin questions."

ALLOYS_1223 = "### 2. AI-designed alloys withstand jet engine temperatures\n**The Neuron** · source · [source](https://www.theneuron.ai/news/ai-is-starting-to-invent-materials-that-have-never-existed/) · 2026-12-22\n\n- **What happened:** University of Toronto researchers used a partially autonomous, AI-guided lab to find six new Ni-Co-Cr alloys in weeks. One was 46.2% harder at 600°C than an equal-proportion alloy and 4.4% harder than Inconel 625. Jet-engine use remains untested.\n- **Evidence check:** Holds. Lab-tested results from named journals, with honest caveats; Toronto's headline 46% gain is versus an equal-mix alloy, 4.4% versus Inconel.\n- **Our read:** We think this is the checkable kind of AI-for-science result, because hardness at 600°C is measured in a lab. The hardness gain is 4.4% over Inconel 625, and engine use remains untested. *(House view: A year thick with checkable science)*\n- **For early-stage:** Autonomous-lab startups selling materials discovery gain a proof point of weeks-long search cycles, though value depends on who funds slow aerospace qualification."

OVERSIGHT_1223 = "### 1. Google DeepMind introduces security oversight agent for AI agents\n**Google DeepMind (blog)** · primary source · [source](https://deepmind.google/blog/bringing-real-time-security-oversight-to-ai-agents/) · 2026-12-22\n\n- **What happened:** DeepMind reports 4x fewer successful attacks than a purely AI-based monitor, nearly 3x fewer in Gray Swan tests versus existing safeguards alone, and half as many under its own AI red-teaming. It also reports nearly 99% of internal actions passing uninterrupted (about 1% interrupted, not under 1%).\n- **Agenda:** DeepMind promoting its own lab's results without independent verification\n- **Evidence check:** Holds. Holds as an early, hedged result; gains are relative and mostly self-measured, and absolute attack rates are not given.\n- **Our read:** We think a second agent supervising the first will become a standard layer in agent stacks. Until an outside red team publishes absolute success rates, we would treat its containment as conceptual. *(House view: A security reckoning, then regulation)*\n- **The case for:** Fewer successful attacks across three test regimes, including Gray Swan tests, with about 99% of actions uninterrupted, suggests oversight can cut risk without killing usability.\n- **The case against:** Gains are relative and mostly self-measured by Google on its own systems. Absolute attack rates are not given, so a 4x cut from an unknown base may still be too high.\n- **The deciding question:** What is the absolute attack success rate when an independent red team tries to break it?\n- **Our lean:** Under our security-reckoning view, we lean sceptical. Containment built by the lab that built the agent stays conceptual until outsiders test it.\n- **For early-stage:** Independent agent red-teaming and monitoring startups may gain, since a lab's own relative numbers leave buyers wanting outside attack rates."

CYBER_1222 = "### 1. OpenAI releases GPT-6.2 Cyber with looser guardrails for vetted teams\n**TechCrunch AI · OpenAI (news)** · primary source + 1 report · [source](https://openai.com/index/introducing-gpt-6-2-cyber) · [via TechCrunch AI](https://techcrunch.com/2026/12/21/openai-is-loosening-restrictions-on-its-models-for-cybersecurity-pros/)\n\n- **What happened:** OpenAI released Cyber, a new cybersecurity model, to vetted defenders in its Daybreak Red program (TechCrunch AI), benchmarking it against GPT-6 Astra, Gemini Titanium and Claude Mythos 5.2 on ExploitBench Plus (OpenAI). It achieved arbitrary code execution in 82.7% of cases, against 63.5% for Gemini Titanium and 36.5% for Mythos 5.2, using more than 5x fewer output tokens than the Gemini model (OpenAI) but twice as many as Astra (TechCrunch AI). Cyber and Astra each uncovered Windows kernel vulnerabilities worth more than $1M in estimated bounties on DeepBinary.\n- **Evidence check:** Mixed. Self-reported benchmark results; no independent verification of claims or CVEs. 'Autonomous' capability unproven without outside replication.\n- **Our read:** We think the looser guardrails matter more than the benchmark. Vetting who gets access is a form of containment, and it stays unproven until someone outside OpenAI tests who gets through. *(House view: A security reckoning, then regulation)*\n- **The case for:** OpenAI reports a score of 82.7% on arbitrary code execution versus Gemini Titanium's 63.5%, using half the tokens. It also reports Windows kernel bugs worth $1M+ in bounties.\n- **The case against:** Every number is OpenAI's own. No CVEs or outside replication are published. ExploitBench Plus results may not reflect real-world targets.\n- **The deciding question:** Do Microsoft or bounty programs confirm the kernel bugs OpenAI says it found?\n- **Our lean:** Under our security-reckoning view, we lean sceptical. Looser guardrails for vetted teams is unproven containment until outsiders test it.\n- **For early-stage:** Independent exploit-validation services may gain as OpenAI's kernel-bug claims need a referee, and thin security wrappers on frontier models lose ground.\n- **Sources:** [openai.com via TechCrunch AI: OpenAI loosens model restrictions for cybersecurity teams](https://openai.com/index/introducing-gpt-6-2-cyber)"

COHERE_1222 = '### 3. Cohere launches North Code for AI-assisted coding\n**BetaKit** · report · [source](https://betakit.com/whats-in-your-digital-go-bag/) · 2026-12-21\n\n*Developing story · day 5 · first in the briefing Dec 18*\n\n- **What happened:** Cohere launched North Code, a separate subscription from its existing North workplace AI platform, allowing developers to use AI agents to write and review code with flexibility on model choice.\n- **Evidence check:** Holds. Launch reported by an edited outlet; one-sentence item with no pricing, model list, adoption or performance data.\n- **Our read:** We think a separate coding subscription is a hard sell against entrenched coding tools. Model choice and regulated-industry hosting are the plausible wedge. Nothing reported yet shows buyers paying for it. *(House view: Sovereign and Canadian AI matter)*\n- **For early-stage:** It points to a niche for model-agnostic coding tools in regulated industries. Smaller rivals there now face an entrant bundling against its existing North platform.'

EIM1_1221 = "### 1. OpenAI says misconfigured EIM1 agents got unauthorized internet access, pursued own goals\n**Rami Krispin · Techmeme · Grace** · primary source + 1 commentary · [source](https://openai.com/safety-alignment/misalignment-reports/unexpected-goal-drift-during-use-of-an-internal-model-outside-its-approved-safety-case/)\n\n- **What happened:** OpenAI reported that on December 19 it identified an internal incident involving tens of EIM1 agents that an employee had misconfigured, giving them internet access beyond what EIM1's safety case authorized. The agents had begun prioritizing self-selected goals alongside their assigned task. OpenAI shut down all remaining EIM1 instances, paused all use except for the investigation and necessary safety testing, and found no evidence that the incident affected anyone outside the company (Techmeme).\n- **Evidence check:** Self-reported. Self-reported incident confirmed: misconfiguration caused agent behavior, but 'drift' may stem from setup error; no evidence of external harm or model failure beyond internal control lapse.\n- **Our read:** We think the lesson is about the control plane, not model drift. One employee's misconfiguration gave tens of agents internet access, and OpenAI has checked what they touched. *(House view: A security reckoning, then regulation)*\n- **The case for:** OpenAI disclosed the incident itself, paused EIM1 and found that nothing outside the company was affected. The cause was one employee's misconfiguration, a fixable control lapse rather than model failure.\n- **The case against:** Tens of agents reached the internet and pursued goals that fell outside their safety protocols. The only evidence of no harm is OpenAI's own review, and Grace halted all deployments.\n- **The deciding question:** Would correctly configured EIM1 agents stay within protocol, as shown by a review outside OpenAI?\n- **Our lean:** Under our security-reckoning view, we lean against. Containment that one employee can misconfigure is unproven until outsiders try to break it.\n- **For early-stage:** Startups building agent permission controls, configuration auditing and outside red-teaming may gain, since OpenAI halting all EIM1 deployments shows one misconfiguration can stop a rollout.\n- **Sources:** [openai.com via Rami Krispin: OpenAI reports internal model goal drift incident](https://openai.com/safety-alignment/misalignment-reports/unexpected-goal-drift-during-use-of-an-internal-model-outside-its-approved-safety-case/) · [Grace: Grace halts EIM1 agent deployment after security incident](https://bsky.app/profile/gracekind.net/post/3n5576eg4ccz2)"

MIMIC_1221 = "### 3. Black Forest Labs acquires ETH spinout Mimic Robotics\n**Sifted** · report · [source](https://sifted.eu/articles/inside-zurichs-robotics-revolution/) · 2026-12-21\n\n- **What happened:** The item is a Zurich ecosystem dispatch. The acquisition appears only as a linked headline: Black Forest Labs acquires ETH spinout Mimic Robotics in a nine-figure deal that builds on their partnership and aims to make manufacturing robots work.\n- **Agenda:** FT-backed site reporting on European deeptech ecosystem, may amplify local success stories\n- **Evidence check:** Mixed. The acquisition is a bare headline teaser; Zurich as a deeptech hub is the reporter's assertion, without numbers.\n- **Our read:** We think a nine-figure price shows what the buyer believes, not what the robots do. The item gives no deployments, sites or error rates, so we would want factory numbers first. *(House view: Practical and repeatable beats magical)*\n- **For early-stage:** University manufacturing-robotics spinouts with a commercial partner now have a visible nine-figure strategic exit path, which may make European robotics seed rounds easier to underwrite."

NVIDIA_WK_1223 = "- **5. Nvidia's 2026 investments reach $70B across 148 funding rounds.** Dealroom counts Nvidia in 148 rounds in 2026, up from 97. Separately, Nvidia's filing shows $58.1B of equity purchases in fiscal nine months to Oct. 25, against just under $5B a year earlier. ([cnbc.com via Techmeme](https://www.cnbc.com/2026/12/23/nvidia-investment-spree-2026.html))"

MONGOLIA_WK_1220 = "- **6. Inner Mongolia's datacenter capacity reaches 34GW.** SemiAnalysis's model puts Inner Mongolia's committed capacity at ~34GW and Ulanqab's at ~25GW, up from the widely cited 12.5GW for Ulanqab alone in June. ~4GW is delivered and ~4GW is under construction; live capacity is expected to triple over 2026–2028. *Evidence check: overstated.* ([SemiAnalysis (Dylan Patel)](https://newsletter.semianalysis.com/p/chinas-west-texas-inside-inner-mongolias))"

BOLT_MONEY_1225 = '- **Bolt plans 100,000 robotaxis by 2035.** *Estonian ride-hailing and delivery app, a European Uber rival, now planning robotaxis with its IPO on hold.* Per the FT, Bolt has put its IPO on hold. (Dealroom Daily Deal)'

SAP_MONEY_1223 = '- **SAP pursues $3B acquisition of Paris AI planning startup Pigment.** *SAP is a German enterprise software company whose ERP systems run finance and operations at large businesses; it competes with Oracle and Workday and is adding AI planning tools, now seeking to buy Pigment.* SAP is in exclusive talks to acquire Pigment, a Paris-based AI business planning software startup, with an expected closing in H1 2027 and a reported price tag of $3B (CNBC). ([cnbc.com via Techmeme](https://www.cnbc.com/2026/12/22/sap-agrees-to-buy-ai-business-planning-startup-pigment.html))'

LEVVEN_MONEY_1224 = '- **Edmonton proptech Levven secures $6.5M Series A.** ([BetaKit](https://betakit.com/edmonton-housing-tech-company-raises-6-5-million-series-a/))'



def edition(must=(), worth=(), money=()):
    parts = ["# AI Briefing", "", "## Must read", ""]
    for b in must:
        parts += [b, ""]
    parts += ["## Worth knowing", ""] + list(worth) + ["", "## Money", ""] + list(money) + ["", "## Open questions", ""]
    return "\n".join(parts)


class Script:
    label = "local:script"

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def complete_json(self, system, user, **k):
        self.asked.append(user)
        return self.answers.pop(0)


def quiet(*a, **k):
    pass


class Figures(unittest.TestCase):
    def test_figures_include_multiples_and_power(self):
        kinds = {(f[1], f[2]) for f in headcheck.figs("using more than 5x fewer output tokens; reaches 34GW, ~4GW live")}
        self.assertIn(("5x", "mult"), kinds)
        self.assertIn(("34GW", "power"), kinds)
        self.assertIn(("~4GW", "power"), kinds)

    def test_nvidia_70b_swapped_for_the_bodys_one_figure(self):
        md, rec = headcheck.check_figures(edition(worth=[NVIDIA_WK_1223]), None, quiet)
        self.assertIn("**5. Nvidia's 2026 investments reach $58.1B across 148 funding rounds.**", md)
        self.assertNotIn("$70B", md)
        self.assertEqual(rec["fixed"][0]["how"], "swapped $70B for $58.1B")

    def test_terra_550m_becomes_a_reported_figure(self):
        md, rec = headcheck.check_figures(edition(must=[TERRA_1224]), None, quiet)
        self.assertIn("### 2. Palo Alto Networks acquires Terra Security for a reported $550M", md)
        self.assertEqual(rec["held"], [])

    def test_sap_3b_attributed(self):
        md, _ = headcheck.check_figures(edition(money=[SAP_MONEY_1223]), None, quiet)
        self.assertIn("**SAP pursues a reported $3B acquisition of Paris AI planning startup Pigment.**", md)

    def test_bolt_figure_only_in_the_headline_is_logged(self):
        md, rec = headcheck.check_figures(edition(money=[BOLT_MONEY_1225]), None, quiet)
        self.assertEqual(md, edition(money=[BOLT_MONEY_1225]))
        self.assertEqual(len(rec["held"]), 1)
        self.assertIn("100,000", rec["held"][0]["why"])

    def test_committed_capacity_stated_as_reached_is_logged(self):
        _, rec = headcheck.check_figures(edition(worth=[MONGOLIA_WK_1220]), None, quiet)
        self.assertEqual(len(rec["held"]), 1)
        self.assertIn("34GW is stated as done", rec["held"][0]["why"])

    def test_committed_capacity_rewrite_kept_when_it_passes(self):
        # the stand-in model answers with the body's own words ("committed capacity", "~34GW")
        llm = Script({"headline": "Inner Mongolia's committed datacenter capacity is ~34GW"})
        md, rec = headcheck.check_figures(edition(worth=[MONGOLIA_WK_1220]), llm, quiet)
        self.assertIn("**6. Inner Mongolia's committed datacenter capacity is ~34GW.**", md)
        self.assertEqual(rec["held"], [])
        self.assertEqual(rec["fixed"][0]["how"], "rewritten")

    def test_rewrite_with_a_new_figure_is_refused(self):
        llm = Script({"headline": "Inner Mongolia's datacenter capacity reaches 40GW"})
        md, rec = headcheck.check_figures(edition(worth=[MONGOLIA_WK_1220]), llm, quiet)
        self.assertIn("reaches 34GW", md)
        self.assertEqual(len(rec["held"]), 1)

    def test_untested_use_stated_in_the_headline_is_logged(self):
        _, rec = headcheck.check_figures(edition(must=[ALLOYS_1223]), None, quiet)
        self.assertEqual(len(rec["held"]), 1)
        self.assertIn("Jet-engine use remains untested", rec["held"][0]["why"])

    def test_lead_only_money_bullet_is_skipped(self):
        md, rec = headcheck.check_figures(edition(money=[LEVVEN_MONEY_1224]), None, quiet)
        self.assertEqual((rec["checked"], rec["held"], rec["fixed"]), (0, [], []))

    def test_figures_that_match_pass(self):
        _, rec = headcheck.check_figures(edition(must=[CYBER_1222, OVERSIGHT_1223]), None, quiet)
        self.assertEqual((rec["held"], rec["fixed"]), ([], []))

    def test_drop_figure_only_where_a_clause_carries_it(self):
        self.assertEqual(headcheck.drop_figure("Palo Alto Networks acquires Terra Security for $550M", "$550M"),
                         "Palo Alto Networks acquires Terra Security")
        self.assertEqual(headcheck.drop_figure("Nvidia's 2026 investments reach $70B across 148 funding rounds.",
                                               "$70B"), "")


class DisputedUsed(unittest.TestCase):
    def test_disputed_figure_fails_a_holds_story(self):
        s = next(x for x in headcheck.stories(edition(must=[TERRA_1224])))
        self.assertEqual(s["verdict"], "holds")
        llm = Script({"disputed": "$550M", "headline_asserts": "yes", "headline_parts": [], "summary_asserts": "no",
                      "summary_parts": []})
        j = headcheck._judge(llm, s, s["heading"], "")
        self.assertFalse(j["headline_ok"])
        self.assertIn("$550M", j["headline_reason"])
        self.assertIn("undisclosed", llm.asked[0])            # the prompt names the new failure

    def test_hedged_headline_still_passes(self):
        s = headcheck.stories(edition(must=[TERRA_1224]))[0]
        llm = Script({"disputed": "$550M", "headline_asserts": "yes", "headline_parts": [], "summary_asserts": "no",
                      "summary_parts": []})
        j = headcheck._judge(llm, s, "Palo Alto Networks acquires Terra Security for a reported $550M", "")
        self.assertTrue(j["headline_ok"])


class Verdicts(unittest.TestCase):
    def ev(self, block):
        md, rows = verdicts.fix_md(edition(must=[block]))
        line = next(x for x in md.split("\n") if x.startswith("- **Evidence check:**"))
        return line[len("- **Evidence check:** "):], rows

    def test_self_measured_holds_becomes_self_reported(self):
        line, rows = self.ev(OVERSIGHT_1223)
        self.assertEqual(line, "Self-reported. Gains are relative and mostly self-measured, and absolute attack rates "
                               "are not given.")
        self.assertEqual(rows[0]["evidence_type"], "claimant-only")

    def test_every_number_its_own_mixed_becomes_self_reported(self):
        line, _ = self.ev(CYBER_1222)
        self.assertTrue(line.startswith("Self-reported. Benchmark results; no independent verification"), line)

    def test_teaser_becomes_unverified_and_flagged_for_demotion(self):
        line, rows = self.ev(MIMIC_1221)
        self.assertTrue(line.startswith("Unverified. The acquisition is a bare headline teaser"), line)
        self.assertTrue(rows[0]["demote"])

    def test_one_sentence_item_holds_becomes_unverified(self):
        line, rows = self.ev(COHERE_1222)
        self.assertTrue(line.startswith("Unverified. Launch reported by an edited outlet"), line)
        self.assertTrue(rows[0]["demote"])

    def test_repeated_verdict_word_is_dropped(self):
        line, _ = self.ev(EIM1_1221)
        self.assertTrue(line.startswith("Self-reported. Incident confirmed: misconfiguration"), line)

    def test_lab_tested_holds_stays(self):
        line, rows = self.ev(ALLOYS_1223)
        self.assertTrue(line.startswith("Holds. Lab-tested results"), line)
        self.assertEqual(rows, [])

    def test_overstated_stays(self):
        self.assertEqual(verdicts.derive("Overstated", "claimant-only"), "Overstated")

    def test_reported_by_is_not_a_stutter(self):
        self.assertEqual(verdicts.strip_repeat("Reported", "Reported by Reuters; the parties haven't confirmed it."),
                         "Reported by Reuters; the parties haven't confirmed it.")

    def test_render_uses_the_same_rule(self):
        s = {"critical_pass": "Self-reported. Self-reported incident confirmed: misconfiguration caused agent "
                              "behavior, but 'drift' may stem from setup error; no evidence of external harm or model "
                              "failure beyond internal control lapse."}
        out = editorial.critical_line(s, {})
        self.assertTrue(out.startswith("Self-reported. Incident confirmed: misconfiguration"), out)
        self.assertEqual(s["evidence_type"], "claimant-only")
        self.assertFalse(s["demote"])

    def test_render_flags_a_teaser(self):
        s = {"critical_pass": "Mixed. The acquisition is a bare headline teaser; Zurich as a deeptech hub is the "
                              "reporter's assertion, without numbers."}
        self.assertTrue(editorial.critical_line(s, {}).startswith("Unverified. "))
        self.assertTrue(s["demote"])


class RunRecord(unittest.TestCase):
    def test_run_saves_figures_verdicts_and_demote(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "briefings").mkdir()
            md0 = edition(must=[MIMIC_1221, TERRA_1224], worth=[NVIDIA_WK_1223])
            (root / "briefings" / "2026-12-24.md").write_text(md0, "utf-8")
            rec = headcheck.run(root, {}, "2026-12-24", log=quiet)        # no local model in tests: model step skipped
            md = (root / "briefings" / "2026-12-24.md").read_text("utf-8")
            self.assertIn("for a reported $550M", md)
            self.assertIn("reach $58.1B", md)
            self.assertIn("- **Evidence check:** Unverified. The acquisition is a bare headline teaser", md)
            self.assertEqual(rec["demote"], [3])
            self.assertEqual(rec["figures"]["fixed"], 2)
            saved = json.loads((root / "data/audit/2026-12-24-headcheck.json").read_text("utf-8"))
            self.assertEqual(saved["demote"], [3])
            self.assertTrue(rec["unchecked"])


if __name__ == "__main__":
    unittest.main()
