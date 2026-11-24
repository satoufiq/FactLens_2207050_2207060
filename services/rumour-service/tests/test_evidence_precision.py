"""
Saying nearly the same thing is not support.

Each case is a way an article once counted as support for a claim it does not
support: another figure, a preview, another year, another person, the two sides
swapped, or the subject alone. Every false-support case has a true-support twin,
so the checks cannot pass by refusing everything.
"""

from __future__ import annotations

import pytest

from src.services.claim_preprocessing_service import ClaimPreprocessingService
from src.services.evidence_matching_service import EvidenceMatchingService
from src.utils.bn_text import build_claim_frame, is_light_verb, norm
from src.utils.quantities import quantities, values_in

PRE = ClaimPreprocessingService()


def look(claim, title, content=""):
    item = {"title": title, "content": content, "url": "https://example.com/n", "published_date": "2026-11-23"}
    return EvidenceMatchingService().analyze_evidence_item(PRE.process_claim(claim), item)


ARRESTS = "চট্টগ্রাম রেঞ্জে ২৪ ঘণ্টায় ৭০২ জনকে গ্রেফতার করা হয়েছে"
REMAND = "সুইডেন আসলামকে ৫ দিনের রিমান্ড দেওয়া হয়েছে"
FINAL = "সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠেছে বাংলাদেশ"
LOST = "সাফ চ্যাম্পিয়নশিপের সেমিফাইনালে পাকিস্তানের কাছে ১-০ গোলে হেরেছে বাংলাদেশ"
MEETING = "প্রধানমন্ত্রী তারেক রহমানের সঙ্গে বৈঠক করেছেন এনসিপি নেতারা"
HOUSE = "নাহিদ ইসলামের বাড়িতে অগ্নিসংযোগ করা হয়েছে"
RENEWED = "গঙ্গা পানি বণ্টন চুক্তি নবায়ন করেছে বাংলাদেশ ও ভারত"
ABROAD = "Andaleeve Rahman Partho has left the country with his family"
BEAT = "Pakistan beat Bangladesh 1-0 in the SAFF Championship semi-final"


@pytest.mark.parametrize("claim, title, content", [
    (ARRESTS, "চট্টগ্রাম রেঞ্জে ২৪ ঘণ্টায় গ্রেফতার ৭০২", ""),
    (ARRESTS, "চট্টগ্রাম রেঞ্জে বিশেষ অভিযান", "চট্টগ্রাম রেঞ্জে গত ২৪ ঘণ্টায় ৭০২ জনকে গ্রেফতার করেছে পুলিশ।"),
    (REMAND, "শীর্ষ সন্ত্রাসী সুইডেন আসলাম ৫ দিনের রিমান্ডে", ""),
    (REMAND, "সুইডেন আসলামকে পাঁচ দিনের রিমান্ড", ""),                        # written as a word
    (FINAL, "সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠেছে বাংলাদেশ, প্রতিপক্ষ ভারত", ""),
    (FINAL, "সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠল বাংলাদেশ", ""),                     # another form of the verb
    (LOST, "সাফ চ্যাম্পিয়নশিপের সেমিফাইনালে পাকিস্তানের কাছে ১-০ গোলে হেরে বিদায় বাংলাদেশের", ""),
    (MEETING, "প্রধানমন্ত্রী তারেক রহমানের সঙ্গে এনসিপি নেতাদের বৈঠক", ""),
    (HOUSE, "নাহিদ ইসলামের বাড়িতে অগ্নিসংযোগ", ""),
    (RENEWED, "গঙ্গা পানি বণ্টন চুক্তি নবায়ন করল বাংলাদেশ ও ভারত", ""),
    (ABROAD, "Partho leaves with family", "Andaleeve Rahman Partho has left the country with his family, airport officials said."),
    (BEAT, "Pakistan beat Bangladesh 1-0 in SAFF Championship semi-final", ""),
    (BEAT, "SAFF Championship: Pakistan in the final", "Pakistan reached the SAFF Championship final after defeating hosts Bangladesh 1-0 in the semi-final."),
    ("Bangladesh and India begin two-day Joint Rivers Commission meeting in Dhaka",
     "Bangladesh, India begin two-day Joint Rivers Commission meeting in Dhaka", ""),
])
def test_the_same_statement_supports(claim, title, content):
    assert look(claim, title, content)["stance"] == "SUPPORTING"


@pytest.mark.parametrize("claim, title, content", [
    # another figure
    (ARRESTS, "চট্টগ্রাম রেঞ্জে ২৪ ঘণ্টায় ৯৪৭ জনকে গ্রেফতার করা হয়েছে", ""),
    (ARRESTS, "চট্টগ্রাম রেঞ্জে ২৪ ঘণ্টায় ১ হাজার ৮৭ জনকে গ্রেফতার", ""),
    (REMAND, "সুইডেন আসলামকে ১০ দিনের রিমান্ড দেওয়া হয়েছে", ""),
    ("আফগানিস্তান এ দলকে ৮ উইকেটে হারিয়েছে বাংলাদেশ এ দল", "আফগানিস্তান এ দলকে ১ উইকেটে হারিয়েছে বাংলাদেশ এ দল",
     "আফগানিস্তান এ দল ৮ উইকেট হারিয়ে ১৫০ রান করে।"),
    # the subject alone, or somebody else doing it
    (FINAL, "সাফ চ্যাম্পিয়নশিপের ফাইনালে পাকিস্তান, বাংলাদেশকে হতাশ করল", ""),
    (FINAL, "ভারত-পাকিস্তান মহারণ", "বাংলাদেশের হৃদয় ভেঙে প্রথমবারের মতো সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠেছে পাকিস্তান।"),
    (FINAL, "মুখোমুখি বাংলাদেশ-পাকিস্তান", "শ্রীলঙ্কাকে হারিয়ে সাফ চ্যাম্পিয়নশিপের সেমিফাইনালে উঠেছে বাংলাদেশ।"),
    # part of a short claim left out
    ("আকাশ থেকে সোনার বৃষ্টি হয়েছে", "আকাশ থেকে হঠাৎ বৃষ্টি হয়েছে", ""),
    # still to come
    (FINAL, "সাফ চ্যাম্পিয়নশিপের ফাইনালে ওঠার লড়াইয়ে আজ বাংলাদেশ", ""),
    (MEETING, "প্রধানমন্ত্রী তারেক রহমানের সঙ্গে বৈঠকে বসতে যাচ্ছেন এনসিপি নেতারা", ""),
    # another year
    (FINAL, "মুখোমুখি বাংলাদেশ-পাকিস্তান", "২০০৫ সালের সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠেছিল বাংলাদেশ।"),
    (FINAL, "মুখোমুখি বাংলাদেশ-পাকিস্তান", "২১ বছর আগে সাফ চ্যাম্পিয়নশিপের ফাইনালে উঠেছিল বাংলাদেশ।"),
    # the two sides swapped
    ("পাকিস্তানকে হারিয়ে চ্যাম্পিয়ন হয়েছে বাংলাদেশ", "বাংলাদেশকে হারিয়ে চ্যাম্পিয়ন হয়েছে পাকিস্তান", ""),
    (LOST, "সাফ চ্যাম্পিয়নশিপের সেমিফাইনালে বাংলাদেশের কাছে ১-০ গোলে হেরেছে পাকিস্তান", ""),
    ("Bangladesh beat Pakistan 1-0 in the SAFF Championship semi-final", "Pakistan beat Bangladesh 1-0 in SAFF Championship semi-final", ""),
    ("Bangladesh beat Pakistan 1-0 in the SAFF Championship semi-final", "SAFF Championship semi-final: Bangladesh lose to Pakistan",
     "Bangladesh were beaten by Pakistan 1-0 in the SAFF Championship semi-final."),
    # somebody else's house
    (HOUSE, "এমপির বাড়িতে আগুন", "নুসরাত তাবাসসুমের বাড়িতে অগ্নিসংযোগের ঘটনায় ক্ষোভ জানিয়েছেন নাহিদ ইসলাম।"),
    # uncertain, or something around it did not happen
    (RENEWED, "গঙ্গা পানি বণ্টন চুক্তি নবায়ন নিয়ে অনিশ্চয়তা", ""),
    (RENEWED, "নদী কমিশনের বৈঠক", "গঙ্গা পানি বণ্টন চুক্তি নবায়ন বাংলাদেশ ও ভারত বৈঠকের আলোচ্যসূচিতে রাখা হয়নি।"),
    # English: other words about the same people, or a place left out
    (ABROAD, "Andaleeve Rahman Partho's wife barred from going abroad", "My family members will go abroad after permission, says Partho."),
    ("Bangladesh and India begin two-day Joint Rivers Commission meeting in Dhaka",
     "Bangladesh and India wrap up two-day Joint Rivers Commission meeting in Kolkata", ""),
    # a link to another story inside the article
    (FINAL, "সাফ চ্যাম্পিয়নশিপ", "সাফ চ্যাম্পিয়নশিপে বাংলাদেশ বিদায় নিয়েছে।\nআরও পড়ুন: এশিয়া কাপের ফাইনালে উঠেছে বাংলাদেশ\nশেষ।"),
])
def test_nearly_the_same_statement_is_not_support(claim, title, content):
    assert look(claim, title, content)["stance"] != "SUPPORTING"


def test_a_refutation_still_contradicts_whatever_the_figures():
    assert look(ARRESTS, "চট্টগ্রাম রেঞ্জে ৭০২ জনকে গ্রেফতারের খবর ভুয়া")["stance"] == "CONTRADICTING"
    assert look("ফজলুর রহমান সংসদ সদস্য পদ থেকে পদত্যাগ করেছেন", "সংসদ সদস্য পদ থেকে ফজলুর রহমানের পদত্যাগের দাবি ভুয়া")["stance"] == "CONTRADICTING"


@pytest.mark.parametrize("claim, focus", [
    (MEETING, "বৈঠক"),
    ("আন্দালিভ রহমান পার্থ সপরিবারে দেশত্যাগ করেছেন", "দেশত্যাগ"),      # not a form of দেওয়া
    ("পদত্যাগ করেছেন প্রধানমন্ত্রী", "পদত্যাগ"),
])
def test_what_the_claim_asserts(claim, focus):
    assert build_claim_frame(claim).focus == [norm(focus)]


def test_a_verb_with_its_own_meaning_is_taken_with_its_object():
    frame = build_claim_frame(FINAL)        # the subject after the verb is not part of it
    assert frame.focus == [norm("ফাইনাল"), norm("উঠেছ")] and frame.focus_needed == 2 and frame.subject == norm("বাংলাদেশ")


def test_nouns_are_not_light_verbs():
    assert all(is_light_verb(norm(w)) for w in ("করেছে", "দিয়েছেন", "নিয়েছে", "হয়েছে", "লাগে", "পড়েছে"))
    assert not any(is_light_verb(norm(w)) for w in ("দেশত্যাগ", "নেতারা", "কর্মবিরতি", "দেশ"))


@pytest.mark.parametrize("text, values", [
    ("১ হাজার ৮৭ জন", [1087]), ("২ কোটি ৫০ লাখ টাকা", [25_000_000]), ("৫৩.২৩ শতাংশ", [53.23]), ("১,০০০ টাকা", [1000]),
    ("10 lakh people", [1_000_000]), ("১-০ গোলে", [1, 0]),
])
def test_figures_are_read_however_they_are_written(text, values):
    assert [q.value for q in quantities(text)] == values


@pytest.mark.parametrize("text, kind", [
    ("২০০৫ সালের আসর", "year"), ("৩ অক্টোবর ১৯৪৮", "date"), ("কিশোরগঞ্জ-৪ আসন", "label"), ("গত ২৪ ঘণ্টায়", "label"), ("২০০০ টাকা", "figure"),
])
def test_years_dates_and_labels_are_not_figures(text, kind):
    assert quantities(text)[0].kind == kind


def test_number_words_count_in_articles():
    assert {5.0, 1.0} <= values_in("পাঁচ দিনের রিমান্ড, by one wicket")
