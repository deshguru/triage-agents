"""A scripted stand-in for the chat model, so that tests run the real agent loop offline."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


class ScriptedModel(GenericFakeChatModel):
    """Plays back a fixed list of messages. ``bind_tools`` is a no-op."""

    def bind_tools(self, tools, **kwargs):
        return self


def call(name, args, i):
    return {"name": name, "args": args, "id": f"call_{i}", "type": "tool_call"}


def scripted(*steps):
    """A model that makes each ``(tool name, args)`` call in turn, then replies with the last step."""
    calls = [AIMessage("", tool_calls=[call(n, a, i)]) for i, (n, a) in enumerate(steps[:-1], 1)]
    return ScriptedModel(messages=iter([*calls, AIMessage(steps[-1])]))
