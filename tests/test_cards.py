from nexus_connector_teams.contracts import ApprovalPrompt, TextMetadata
from nexus_connector_teams.platform import approval_card


def test_approval_card_contains_compact_webhook_payloads() -> None:
    prompt = ApprovalPrompt(
        metadata=TextMetadata("user", "conversation-1", "", "", "", "msteams"),
        tool_id="tool-1",
        tool_name="deploy",
        tool_input='{"environment":"prod"}',
        session_id="teams:conversation-1",
    )

    card = approval_card(prompt).model_dump(by_alias=True, exclude_none=True)

    assert card["version"] == "1.4"
    assert card["body"][2]["fontType"] == "Monospace"
    assert card["actions"][0]["data"] == {
        "s": "teams:conversation-1",
        "t": "tool-1",
        "n": "deploy",
        "a": True,
    }
    assert card["actions"][1]["data"]["a"] is False
