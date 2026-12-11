import httpx
import pytest

from local_LLM_policy_mapping.client import LocalPolicyClient, chat_request, normalize_server


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:8081", "http://example.com:8081", "http://127.0.0.1.example.com:8081",
    "http://user@127.0.0.1:8081", "http://127.0.0.1:8081/elsewhere", "http://127.0.0.1:8081/?x=1",
])
def test_only_loopback_server_is_allowed(url):
    with pytest.raises(ValueError):
        normalize_server(url)


def test_inline_image_and_schema_are_preserved():
    schema = {"type": "object", "properties": {"approved": {"type": "boolean"}}}
    image = {"type": "input_image", "image_url": "data:image/png;base64,eHl6"}
    payload = {"model": "policy-local", "instructions": "Unchanged rules",
               "input": [{"role": "user", "content": [image]}], "max_output_tokens": 1024,
               "text": {"format": {"name": "Review", "strict": True, "schema": schema}}}
    wire = chat_request(payload)
    assert wire["messages"] == [
        {"role": "system", "content": "Unchanged rules"},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": image["image_url"]}}]},
    ]
    assert wire["response_format"]["json_schema"]["schema"] == schema
    image["image_url"] = "https://example.com/image.png"
    with pytest.raises(ValueError):
        chat_request(payload)


def test_large_string_bounds_stay_in_the_canonical_schema():
    from pydantic import BaseModel, Field, ValidationError

    class Evidence(BaseModel):
        quote: str = Field(min_length=5, max_length=10000)

    schema = Evidence.model_json_schema()
    wire = chat_request({"model": "policy-local", "instructions": "Review the evidence.", "input": [],
        "max_output_tokens": 256, "text": {"format": {"name": "Evidence", "schema": schema}}})
    grammar = wire["response_format"]["json_schema"]["schema"]
    assert grammar["required"] == ["quote"]
    assert grammar["properties"]["quote"]["minLength"] == 5
    assert "maxLength" not in grammar["properties"]["quote"]
    assert schema["properties"]["quote"]["maxLength"] == 10000
    with pytest.raises(ValidationError):
        Evidence.model_validate({"quote": "a" * 10001})


def test_length_stop_cannot_enter_policy_validation():
    def reply(request):
        assert request.url.host == "127.0.0.1"
        return httpx.Response(200, json={"model": "policy-local",
            "choices": [{"finish_reason": "length", "message": {"content": "{}"}}]})

    with LocalPolicyClient({"model": "policy-local", "server": "http://localhost:8081/v1"},
                           transport=httpx.MockTransport(reply)) as client:
        client.runtime = {"context_tokens": 65536}
        result = client.create(model="policy-local")
        assert result.status == "incomplete"
        assert result.raw_response["choices"][0]["finish_reason"] == "length"
