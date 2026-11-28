from nova.core.plan import MAX_PLAN_STEPS, MAX_STEP_CHARS, parse_plan


def test_parses_plain_json():
    plan = parse_plan('{"needs_tools": true, "answer": null, "plan": ["a", "b"]}')
    assert plan is not None
    assert plan.needs_tools is True
    assert plan.steps == ("a", "b")
    assert plan.answer is None


def test_parses_json_in_code_fence_with_prose():
    text = 'Here you go:\n```json\n{"needs_tools": false, "answer": "Hi", "plan": []}\n```'
    plan = parse_plan(text)
    assert plan is not None
    assert plan.needs_tools is False
    assert plan.answer == "Hi"


def test_unusable_output_returns_none():
    for text in ("", "no json here", "{broken", "[1, 2]", '{"needs_tools": "yes"}'):
        assert parse_plan(text) is None, text


def test_wrong_field_types_return_none():
    assert parse_plan('{"needs_tools": true, "plan": "not a list"}') is None
    assert parse_plan('{"needs_tools": true, "plan": [1, 2]}') is None
    assert parse_plan('{"needs_tools": false, "answer": 5}') is None


def test_steps_are_bounded_and_blank_steps_dropped():
    many = ", ".join(['"step"'] * (MAX_PLAN_STEPS + 5))
    plan = parse_plan('{"needs_tools": true, "plan": [' + many + ', "  "]}')
    assert plan is not None
    assert len(plan.steps) == MAX_PLAN_STEPS

    long_step = "x" * (MAX_STEP_CHARS + 50)
    plan = parse_plan('{"needs_tools": true, "plan": ["' + long_step + '"]}')
    assert plan is not None
    assert len(plan.steps[0]) == MAX_STEP_CHARS


def test_blank_answer_becomes_none():
    plan = parse_plan('{"needs_tools": false, "answer": "   ", "plan": []}')
    assert plan is not None
    assert plan.answer is None
