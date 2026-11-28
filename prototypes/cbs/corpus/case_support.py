def req(
    rid,
    page,
    quote,
    statement,
    *,
    anchor=None,
    state="STATED",
    question=None,
    timed=None,
    extra=()
):
    return {
        "id": rid,
        "statement": statement,
        "state": state,
        "timed": bool(anchor) if timed is None else timed,
        "anchor_quote": anchor,
        "question": question,
        "quotes": [(page, quote), *extra],
    }


def inp(i, kind, rules, *, scope="runtime", required=True, **more):
    return {
        "id": i,
        "label": i.replace("_", " "),
        "kind": kind,
        "scope": scope,
        "rules": rules,
        "required": required,
        **more,
    }


def history(i, rules, fields, *, required=True):
    return inp(
        i,
        "history",
        rules,
        required=required,
        record_fields={"key": "string", **fields},
        required_record_fields=["key"],
    )


def e(key, field, value):
    return {"key": key, "field": field, "equals": value}


def scenario(i, values, expect, covers, *, absent=(), questions=(), counts=()):
    return {
        "id": i,
        "input": values,
        "expect": expect,
        "covers": covers,
        "absent": list(absent),
        "question_ids": list(questions),
        "counts": [{"prefix": prefix, "count": count} for prefix, count in counts],
    }


def oracle(cases, basis):
    return {
        "authored_by": "assistant source review; same assistant as program author",
        "basis": basis,
        "provenance": "assistant_source_review",
        "scenarios": cases,
    }
