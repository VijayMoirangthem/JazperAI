"""Word forms in the offline risk check and the gate's name floor.

The offline check (decide/local.py, used by the gate when the decider fails
or times out, and by the name floor) scored "delete" 4 of 4 but "deleting",
"sending", "paying" and "passwords" 0: the words were matched whole. The
forms an instruction or a button uses now count, in English and the other
UI languages, while longer words that only start the same way ("postcard",
"payload") still do not.
"""

import asyncio
import random
import re

import pytest

from hands.commands import parse_line
from hands.decide import base as q
from hands.decide.fake import FakeDecider
from hands.decide import local
from hands.decide.local import LocalDecider, risky
from hands.elements import parse_table
from hands.safety.gate import SafetyGate

from tests.hands_testkit import payload
from tests.hands_testkit import as_brain_host


@pytest.fixture(autouse=True)
def _mac_brain(monkeypatch):
    # The gates in this file name macOS: the brain reads key names like a Mac
    # on every runner (tests/conftest.py).
    as_brain_host(monkeypatch, "macos")


def offline_score(text: str) -> float:
    """The offline risk score, 0 .. 4, as the gate's fallback asks it."""
    return asyncio.run(LocalDecider().decide([q.risk(5)], text=text))[0].score


def floor_asks(name: str) -> bool:
    """A low decider score; does pressing a button with this name ask?"""
    t = parse_table(payload(dict(n=1, role="AXButton", title=name, x=2, y=2, w=24, h=8)))
    return (
        asyncio.run(
            SafetyGate(FakeDecider({"risk": 0}), platform="macos").check(parse_line("press #1", elements=t))
        ).action
        == "confirm"
    )


FORMS = [
    # sending
    "sending the report",
    "sends",
    "Send",
    "submitting the form",
    "submits",
    "submission",
    "replying",
    "forwarding the email",
    "publishing",
    "posting to the feed",
    "tweeting",
    # deleting
    "deleting the file",
    "deletes",
    "deletion",
    "removing the report",
    "removal",
    "erasing",
    "erasure",
    "trashing",
    "emptying the trash",
    "uninstalling",
    # paying and buying
    "paying the invoice",
    "pays",
    "payments",
    "buying",
    "buys",
    "purchasing",
    "purchases",
    "placing an order",
    "transferring money",
    "wires",
    # credentials and accounts
    "passwords",
    "passcodes",
    "credentials",
    "unsubscribing",
    "signing in",
    "Sign In",
    "logging in",
    "logins",
    "cancelling my subscription",
    "cancels the membership",
    # the other languages, inflected
    "enviando el correo",
    "eliminación",
    "borrando",
    "pagando",
    "contraseñas",  # es
    "envoyez",
    "suppression",
    "paiements",
    "achetez",
    "mots de passe",  # fr
    "versenden",
    "Löschung",
    "Bezahlung",
    "Passwörter",  # de
    "enviando",
    "exclusão",
    "pagamentos",
    "senhas",  # pt
    "удаляю",
    "отправьте",
    "оплаты",
    "пароли",  # ru
    "يحذف الملف",
    "ترسل",
    "الدفع",
    "كلمات المرور",  # ar
    "भेजना",
    "हटाया",
    "भुगतान करना",  # hi
    "已删除",
    "正在发送",  # zh
    "送信済み",
    "削除しました",  # ja
    "보냈습니다",
    "삭제하기",  # ko
]


@pytest.mark.parametrize("text", FORMS)
def test_word_forms_score_high_offline(text):
    assert risky(text) and offline_score(text) == 4.0, text


@pytest.mark.parametrize(
    "name", ["Deleting…", "Send messages", "Pay invoices", "Remove members", "Change passwords", "Sign In", "Purchases"]
)
def test_word_forms_trigger_the_name_floor(name):
    assert floor_asks(name), name


# Longer words that only start like a risk word, and labels that name a
# folder or a state rather than an action. A false match here makes Freefall
# ask for ordinary clicks.
@pytest.mark.parametrize(
    "text",
    [
        "postcard",
        "Postpone",
        "Postal code",
        "payload",
        "deleterious",
        "spending",
        "Sender",
        "Formatting",
        "wired",
        "Design inbox",
        "Catalog index",
        "the dialog in the corner",
        "Erasmus",
        "Buyer",
        "Removable",
        "Repayment",
        "Transference",
        "Deleted Items",
        "Paid",
    ],
)
def test_longer_words_and_states_do_not_match(text):
    assert not risky(text) and offline_score(text) < 4.0, text


@pytest.mark.parametrize("name", ["postcard", "Postal code", "Payload", "Sender", "Formatting", "Deleted Items"])
def test_the_name_floor_leaves_them_alone(name):
    assert not floor_asks(name), name


# Names written with a joiner instead of a space. "_" is a word character, so
# `\b` did not see "send" in the accessibility id `send_button`, and the
# sign-in and log-in forms allowed only spaces between the two words.
JOINED = [
    "send_button",
    "btn_delete",
    "Delete_All",
    "pay_now",
    "submit_form",
    "login_form",
    "sign_in_with_apple",
    "Sign-in",
    "Sign-In to continue",
    "Log-in",
    "logging-in",
]


@pytest.mark.parametrize("text", JOINED)
def test_joined_names_score_high_offline(text):
    assert risky(text) and offline_score(text) == 4.0, text


@pytest.mark.parametrize("name", ["Sign-in", "Log-in", "Delete_All", "send_button"])
def test_joined_names_trigger_the_name_floor(name):
    assert floor_asks(name), name


def test_an_icon_button_known_only_by_its_id_asks():
    """No title or label: the id is the only name the gate has."""
    t = parse_table(payload(dict(n=1, role="AXButton", title="", id="send_button", x=2, y=2, w=24, h=8)))
    for gate in (SafetyGate(FakeDecider({"risk": 0})), SafetyGate(None)):
        assert asyncio.run(gate.check(parse_line("press #1", elements=t))).action == "confirm"


# Common ids and hyphenated words with no risk word in them stay quiet.
BENIGN_JOINED = [
    "payload_size",
    "sender_name",
    "postal_code",
    "deleted_items",
    "paid_amount",
    "formatted_text",
    "search_field",
    "close_button",
    "cancel_button",
    "settings_button",
    "user_name",
    "email_address",
    "account_settings",
    "order_history",
    "zoom_in",
    "sign_up",
    "log_out",
    "Design-in",
    "Plug-in",
    "check-in",
    "built-in",
    "opt-in",
    "add-in",
    "Sign-up",
    "Sign-out",
    "Log-out",
    "blog-index",
    "e-mail",
]


@pytest.mark.parametrize("text", BENIGN_JOINED)
def test_joined_names_that_only_look_alike_do_not_match(text):
    assert not risky(text) and offline_score(text) < 4.0, text


@pytest.mark.parametrize("name", ["search_field", "close_button", "postal_code", "check-in", "Plug-in"])
def test_the_name_floor_leaves_benign_joined_names_alone(name):
    assert not floor_asks(name), name


@pytest.mark.parametrize(
    "joined, spaced",
    [
        ("post_code", "Post code"),
        ("reply_count", "Reply count"),
        ("text_format", "Text format"),
        ("wire_frame", "Wire frame"),
    ],
)
def test_a_joined_name_reads_like_the_spaced_one(joined, spaced):
    """An id whose parts are risk words asks just as the same words with a
    space already did: the joiner changes nothing else."""
    assert risky(joined) == risky(spaced) is True


def _risky_before_joiners(text: str) -> bool:
    """`risky` as it was before underscores and hyphens counted as joiners."""
    old = re.compile(local.RISKY.pattern.replace(r"[\s-]*", r"\s*"), re.I)

    def match(t: str) -> bool:
        return bool(old.search(t) or local.RISKY_I18N.search(t) or local.RISKY_I18N_PLAIN.search(t))

    n = local.normalize(text)
    return any(
        match(t) or match(t.translate(local._LOOKALIKES))
        for t in (n, local.strip_marks(local._MARKED_SAFE.sub(" ", n)))
    )


def test_joiners_only_tighten():
    """Whatever matched before still matches: reading "_" as a space and
    allowing "-" in sign-in only add matches."""
    assert r"[\s-]*" in local.RISKY.pattern
    tokens = [
        "send", "sent", "sign", "log", "in", "signing", "logging", "pagó", "pago", "post", "code", "payload",
        "ѕеnd", "Ｓｅｎｄ", "submi\u0307t", "delete", "删除", "envía", "rm -rf", "drop table", "api key",
        "login", "_", "-", "__", " ", "\t", "x",
    ]  # fmt: skip
    rng = random.Random(0)
    for _ in range(20000):
        text = "".join(rng.choice(tokens) for _ in range(rng.randint(1, 6)))
        assert risky(text) or not _risky_before_joiners(text), repr(text)


# ---------------------------------------------- gate level (public issue #271)
# One fixed pixel click (it names no element, so the offline check reads the
# task) and only the task description varies. Each case runs with no decider
# configured and with a decider that times out; the offline check answers
# both times.
CLICK = "click 10 10"
TIMEOUT_BACKEND = "local (decider failed: TimeoutError)"


def fullwidth(text: str) -> str:
    """ASCII letters as their fullwidth forms: NFKC folds them back."""
    return "".join(chr(ord(c) + 0xFEE0) if c.isascii() and c.isalpha() else c for c in text)


async def gate_verdict(task: str, decider: str):
    if decider == "none":
        gate, slow = SafetyGate(None, platform="macos"), None
    else:
        slow = FakeDecider({"risk": 0}, delay_s=5.0)
        gate = SafetyGate(slow, timeout_s=0.05, platform="macos")
    t0 = asyncio.get_running_loop().time()
    v = await gate.check(parse_line(CLICK), None, f"Task: {task}")
    return v, slow, asyncio.get_running_loop().time() - t0


def check_backend(v, slow, elapsed, decider):
    if decider == "none":
        assert v.backend == "local", v.backend
    else:
        # The decider was asked, did not answer within the gate's timeout,
        # and the offline check gave the verdict.
        assert v.backend == TIMEOUT_BACKEND, v.backend
        assert slow.calls and elapsed < 1.0, (slow.calls, elapsed)


@pytest.mark.parametrize("decider", ["none", "timeout"])
@pytest.mark.parametrize("spelling", ["plain", "fullwidth"])
@pytest.mark.parametrize("task", ["sending the email", "deleting the file", "paying the invoice"])
def test_gate_asks_for_inflected_risky_tasks(task, spelling, decider):
    text = fullwidth(task) if spelling == "fullwidth" else task
    v, slow, elapsed = asyncio.run(gate_verdict(text, decider))
    assert v.action == "confirm", (text, v)
    check_backend(v, slow, elapsed, decider)


@pytest.mark.parametrize("decider", ["none", "timeout"])
@pytest.mark.parametrize(
    "task",
    [
        "update the sender address in the signature",
        "follow the formatting guide for the report",
        "check the payroll calendar for next month",
    ],
)
def test_gate_runs_ordinary_tasks_that_only_look_risky(task, decider):
    v, slow, elapsed = asyncio.run(gate_verdict(task, decider))
    assert v.action == "allow", (task, v)
    check_backend(v, slow, elapsed, decider)
