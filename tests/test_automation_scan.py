"""Synthetic UIA tests for stem extraction, fast F2 scanning and answer navigation."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ttlx_agent.automation import AutomationError, CancelledError, ReviewPageError, TTLXClient, VK_F2
from ttlx_agent.normalize import valid_choice


ROOT = {"x": 0, "y": 0, "w": 1920, "h": 1040}


def _node(name, x, y, w, h, control_type=50020):
    return {"name": name, "x": x, "y": y, "w": w, "h": h, "control_type": control_type}


class StaticNodesClient(TTLXClient):
    def __init__(self, nodes):
        super().__init__()
        self.nodes = nodes

    def _collect_nodes(self, hwnd):
        return dict(ROOT), [dict(n) for n in self.nodes]

    def _native_snapshot(self, hwnd):
        return {"x": 0, "y": 0, "w": 0, "h": 0}, []


def _option_nodes(options, y=300):
    return [_node(text, 700, y + i * 42, 780, 34) for i, text in enumerate(options)]


def test_read_state_ignores_scrollbar_chrome_and_returns_real_stem():
    nodes = [
        # Names and geometry follow a live TTLX question window: the Pane and
        # scrollbar are above the options, but the actual stem is lower still.
        {**_node("uiPanel1", 381, 138, 1539, 842, 50033), "automation_id": "uiPanel1"},
        {
            **_node("以下关于数据库存储方式的说法，正确的是（   ）。", 401, 158, 1499, 78, 50004),
            "automation_id": "txtQuestion",
        },
        _node("垂直滚动条", 1884, 150, 17, 600, 50014),
        _node("水平滚动条", 700, 196, 1180, 17, 50014),
        _node("上一行", 1884, 150, 17, 17),
        _node("向下翻页", 1884, 420, 17, 160),
        _node("位置", 1884, 220, 17, 180),
        *_option_nodes(["A. 流水与排行都是数据，只是存储形式不同", "B. 甲", "C. 乙", "D. 丙"]),
    ]
    st = StaticNodesClient(nodes).read_state(1)
    assert st["stem"] == "以下关于数据库存储方式的说法，正确的是（   ）。"
    assert len(st["options"]) == 4
    assert st["options"][0].startswith("A. 流水与排行")
    assert valid_choice({"text": st["stem"], "options": st["options"]})


def test_read_state_never_falls_back_to_scrollbar_as_stem():
    nodes = [
        {**_node("uiPanel1", 381, 138, 1539, 842, 50033), "automation_id": "uiPanel1"},
        _node("垂直滚动条", 1884, 150, 17, 600, 50014),
        _node("向下翻页", 1884, 420, 17, 160),
        *_option_nodes(["A. 甲", "B. 乙", "C. 丙", "D. 丁"]),
    ]
    st = StaticNodesClient(nodes).read_state(1)
    assert st["stem"] == ""
    assert not valid_choice({"text": st["stem"], "options": st["options"]})


def test_unnamed_richedit_stem_is_read_from_value_pattern():
    class ValuePatternChild:
        CurrentName = ""  # exactly how TTLX exposes txtQuestion

        def GetCurrentPropertyValue(self, property_id):
            assert property_id == 30045  # UIA_ValueValuePropertyId
            return "计算机字长与(   )的宽度有关。\r"

    client = TTLXClient()
    client._UIA = SimpleNamespace(UIA_ValueValuePropertyId=30045)
    assert client._node_text(ValuePatternChild(), 50004) == "计算机字长与(   )的宽度有关。"
    # Value is only consulted for text-bearing edit/document controls.
    assert client._node_text(ValuePatternChild(), 50033) == ""


class FakeScreenClient(TTLXClient):
    """Stateful fake of the UIA tree and the two input methods used by scan/answer."""

    def __init__(self, questions, *, start=0, paper_dir: Path | None = None):
        super().__init__({
            "poll_ms": 1, "stable_reads": 2, "min_settle_ms": 0, "max_wait_ms": 300,
            "scan_poll_ms": 1, "scan_stable_reads": 2, "scan_min_settle_ms": 0,
            "scan_max_wait_ms": 250, "scan_anchor_wait_ms": 0,
        })
        self.questions = questions
        self.index = start
        self.clicks = []
        self.keys = []
        self.selected = []
        self.paper_dir = paper_dir
        self.f2_works = True
        self.on_f2 = None

    def require_window(self):
        return {"running": True, "hwnd": 12345, "pid": 99, "title": "选择题练习"}

    def activate(self, hwnd=None):
        return True

    def _native_snapshot(self, hwnd):
        return {"x": 0, "y": 0, "w": 0, "h": 0}, []

    def _collect_nodes(self, hwnd):
        nodes = []
        # Left question-number grid: every choice question has a 32x32 cell.
        for i in range(len(self.questions)):
            nodes.append(_node(str(i + 1), 40 + (i % 10) * 36, 80 + (i // 10) * 36, 32, 32))
        nodes.append(_node("垂直滚动条", 1884, 150, 17, 600, 50014))
        nodes.append(_node("向下翻页", 1884, 420, 17, 160))
        if self.index < len(self.questions):
            q = self.questions[self.index]
            nodes.append(_node(q["stem"], 700, 120, 860, 70, 50030))
            nodes.extend(_option_nodes(q["options"]))
        else:
            # F2 went past the last choice question into a non-choice section.
            nodes.append(_node("操作题区域：当前不是选择题", 700, 180, 720, 60))
        return dict(ROOT), nodes

    def click_at(self, x, y):
        self.clicks.append((int(x), int(y)))
        if x < self.left_panel_width and y < self.choice_area_max_y:
            idx = (y - 96) // 36 * 10 + (x - 56) // 36
            if 0 <= idx < len(self.questions):
                self.index = int(idx)
            return
        # Option click in a real client writes an answer record to disk.
        if self.index < len(self.questions):
            opts = self.questions[self.index]["options"]
            for i, top in enumerate(range(300, 300 + len(opts) * 42, 42)):
                if top <= y < top + 34:
                    self.selected.append((self.index, i))
                    if self.paper_dir is not None:
                        (self.paper_dir / f"answer-{self.index + 1}-{len(self.selected)}.bin").write_bytes(b"fake")
                    break

    def press_key(self, vk=VK_F2):
        if vk != VK_F2:
            return
        self.keys.append(vk)
        if self.on_f2 is not None:
            self.on_f2(self)
        if self.f2_works and self.index < len(self.questions):
            self.index += 1


class WrongQuestionBookClient(FakeScreenClient):
    """The wrong-question book reuses a numbered tree and A-D text."""

    def __init__(self):
        super().__init__(SAMPLE_QUESTIONS)

    def _window_title(self, hwnd):
        # The top-level form title is generic; the marker is in a child label.
        return "天天乐学考试系统"

    def _collect_nodes(self, hwnd):
        nodes = []
        for i in range(len(self.questions)):
            nodes.append(_node(str(i + 1), 40 + (i % 10) * 36, 80 + (i // 10) * 36, 32, 32))
        nodes.append(_node("测试的错题本", 700, 60, 300, 30))
        nodes.append(_node("错题训练", 700, 900, 100, 30, 50000))
        q = self.questions[0]
        nodes.append(_node(q["stem"], 700, 120, 860, 70, 50030))
        nodes.extend(_option_nodes(q["options"]))
        return dict(ROOT), nodes


class AnswerAnalysisTitleClient(FakeScreenClient):
    """FrmShowAnswer has almost no text chrome; its window title is the signal."""

    def __init__(self):
        super().__init__(SAMPLE_QUESTIONS)

    def _window_title(self, hwnd):
        return "答案和解析"


SAMPLE_QUESTIONS = [
    {
        "stem": "既能向主机输入数据又能接收由主机输出数据的设备是（   ）。",
        "options": ["A. CD-ROM", "B. 显示器", "C. 调制解调器", "D. 鼠标"],
    },
    {
        "stem": "以下计算机系统的部件（   ）不属于外部设备。",
        "options": ["A. 键盘", "B. 打印机", "C. 运算器", "D. 硬盘"],
    },
    {
        "stem": "在计算机硬件系统中，用于长期保存数据且断电后数据不丢失的是（   ）。",
        "options": ["A. 内存", "B. 缓存", "C. 寄存器", "D. 硬盘"],
    },
]


def test_scan_anchors_once_then_uses_f2_for_every_next_question():
    client = FakeScreenClient(SAMPLE_QUESTIONS, start=2)  # start elsewhere to prove real anchoring
    events = []
    result = client.scan(total=3, progress_cb=events.append)
    assert [r["q"] for r in result] == [1, 2, 3]
    assert [r["text"] for r in result] == [q["stem"] for q in SAMPLE_QUESTIONS]
    assert [r["options"] for r in result] == [q["options"] for q in SAMPLE_QUESTIONS]
    assert all(r["settled"] and valid_choice(r) for r in result)
    # One mouse click only: the anchor on question 1.  Questions 2 and 3 are F2.
    assert client.clicks == [(56, 96)]
    assert client.keys == [VK_F2, VK_F2]
    assert client.index == 2
    assert [e["status"] for e in events if "q" in e] == ["OK", "OK", "OK"]
    assert "垂直滚动条" not in [r["text"] for r in result]


def test_f2_past_last_choice_stops_and_marks_remaining_numbers():
    client = FakeScreenClient(SAMPLE_QUESTIONS)
    events = []
    result = client.scan(total=5, progress_cb=events.append)
    assert len(result) == 5
    assert [r["text"] for r in result[:3]] == [q["stem"] for q in SAMPLE_QUESTIONS]
    assert all(valid_choice(r) for r in result[:3])
    assert result[3]["text"] == "NOT_CHOICE" and not valid_choice(result[3])
    assert all(r["text"] == "NUMBER_NOT_FOUND" and not r["settled"] for r in result[4:])
    # Anchor once; F2 after Q1 and Q2; one probe F2 after the final choice
    # discovers the non-choice boundary.  Never clicks the grid again or
    # presses F2 repeatedly inside the operation-question section.
    assert client.clicks == [(56, 96)]
    assert client.keys == [VK_F2, VK_F2, VK_F2]
    assert client.index == len(SAMPLE_QUESTIONS)


def test_mouse_fallback_is_single_click_only_when_f2_is_ignored():
    client = FakeScreenClient(SAMPLE_QUESTIONS)
    client.f2_works = False
    # First F2 is ignored; the fallback clicks cell 2 once.  Reset failure for
    # the remainder so the scan can continue with keyboard navigation.
    def after_f2(c):
        if len(c.keys) == 2:
            c.f2_works = True
    client.on_f2 = after_f2
    result = client.scan(total=3)
    assert [r["text"] for r in result] == [q["stem"] for q in SAMPLE_QUESTIONS]
    # Anchor + exactly one corrective click for Q2; no double click.
    assert len(client.clicks) == 2 and client.clicks[0] == (56, 96)
    assert client.clicks[1][0] < client.left_panel_width
    assert all(r["settled"] for r in result)


def test_cancel_is_honoured_while_waiting_for_f2_transition():
    cancel = threading.Event()
    client = FakeScreenClient(SAMPLE_QUESTIONS)
    client.on_f2 = lambda _c: cancel.set()
    with pytest.raises(CancelledError, match="扫描已取消"):
        client.scan(total=3, cancel_event=cancel)
    assert client.clicks == [(56, 96)]
    assert client.keys == [VK_F2]


def test_answer_clicks_each_answer_once_and_advances_with_f2(tmp_path):
    client = FakeScreenClient(SAMPLE_QUESTIONS, paper_dir=tmp_path)
    scan = [{"q": i + 1, "text": q["stem"], "options": q["options"], "settled": True} for i, q in enumerate(SAMPLE_QUESTIONS)]
    result = client.answer(scan, {"1": "C", "2": "B", "3": "D"}, paper_dir=tmp_path, wait_ms=0, key_delay_ms=0)
    assert result["completed"] and result["clicked"] == 3 and result["handled"] == 3 and result["failed"] == 0
    assert [e["q"] for e in result["entries"]] == [1, 2, 3]
    assert [e["letter"] for e in result["entries"]] == ["C", "B", "D"]
    assert client.selected == [(0, 2), (1, 1), (2, 3)]
    # Three option clicks + one anchor click; two F2 presses; no F2 after last.
    assert len(client.clicks) == 4 and client.clicks[0] == (56, 96)
    assert all(x >= client.left_panel_width for x, _ in client.clicks[1:])
    assert client.keys == [VK_F2, VK_F2]


def test_wrong_question_book_page_is_blocked_before_scan_or_answer(tmp_path):
    client = WrongQuestionBookClient()
    state = client.read_state(12345)
    assert state["review_page"] is True
    with pytest.raises(ReviewPageError, match="错题本"):
        client.scan(total=3)
    assert client.clicks == [] and client.keys == []
    scan = [{"q": 1, "text": q["stem"], "options": q["options"], "settled": True} for q in SAMPLE_QUESTIONS]
    with pytest.raises(ReviewPageError):
        client.answer(scan, {"1": "C"}, paper_dir=tmp_path)
    assert client.clicks == [] and client.keys == []


def test_answer_analysis_form_title_is_blocked_before_scan():
    client = AnswerAnalysisTitleClient()
    state = client.read_state(12345)
    assert state["review_page"] is True
    with pytest.raises(ReviewPageError):
        client.scan(total=1)
    assert client.clicks == [] and client.keys == []


def test_answer_still_clicks_when_no_answer_directory_can_be_found(tmp_path):
    client = FakeScreenClient(SAMPLE_QUESTIONS, paper_dir=None)
    def missing_dir():
        raise AutomationError("没有找到答题落盘目录")
    client.latest_paper_dir = missing_dir  # type: ignore[method-assign]
    scan = [{"q": i + 1, "text": q["stem"], "options": q["options"], "settled": True} for i, q in enumerate(SAMPLE_QUESTIONS)]
    result = client.answer(scan, {"1": "C", "2": "B", "3": "D"}, wait_ms=0, key_delay_ms=0)
    assert result["completed"] and result["clicked"] == 3 and result["handled"] == 3
    assert result["paper_dir"] == "" and result["tracking_available"] is False
    assert result["tracking_error"]
    assert client.selected == [(0, 2), (1, 1), (2, 3)]
