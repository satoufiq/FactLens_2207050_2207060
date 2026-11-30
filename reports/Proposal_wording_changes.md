# Proposal wording that no longer matches the system

For the authors of the revised project proposal. Page numbers are those of the PDF
("Page N of 26"). Each item gives the sentence to find and the replacement.

## Page 5, "The result engine weighs them, with evidence given priority"

The system follows this section again (changed on 24 November 2026): clear evidence decides before the model. Only the third
bullet needs changing. **Replace** "When evidence is thin or absent, the model's output decides between Unverified and
Unverified — suspicious pattern." **with:**

> When evidence is thin or absent, BanglaVerify decides alone if it is at least 80% confident (90% for claims tied to a
> moment, such as today or this month). Below that, weaker evidence decides if it points one way; otherwise the claim is
> Unverified, marked as a suspicious pattern when the model leans fake.

**Add** after the list, to define "strong":

> Evidence is strong when one side's combined strength (match quality weighted by source reliability) reaches 0.50 and
> exceeds the other side by 0.15: one credible article that states or denies the claim is enough, one social media post is
> not. The confidence shown is the one the deciding side gave; it is never raised or lowered.

## Page 6, "Result aggregation"

**Replace** "NLI labels" **with** "claim-evidence stance labels". The stance comes from the polarity-aware matcher, not from
an NLI model.

## Page 8, Scam Alert pipeline and "Why rules sit beside the model"

**Remove** the "Structured risk indicator analysis: rule-based checks" step, the sentence "the risk engine combines the
model output, the detected indicators, and the URL signals into a unified score", and the whole section "Why rules
sit beside the model". **Put in their place:**

> ScamNet-BN alone decides the risk level. The signals it found in the message and the checks on any link are shown
> as reasons and never change the level. An earlier version let rules raise the model's result; on BanglaPhish-2026
> (815 unseen messages) this caught no additional scam and raised 34 genuine bKash and Nagad notices to Medium, so
> the rules were removed. If the model cannot answer, the result is "Unable to analyze"; nothing guesses in its place.

## Page 26, conclusion

"Evidence outranks the classifier, so a badly written true report is not called fake" is correct again. **Replace** "Rules
sit beside the scam model, so a verdict has reasons" **with:**

> The scam model's verdict comes with the signals it found, so it has reasons
