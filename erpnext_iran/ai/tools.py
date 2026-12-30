"""The functions of ai/api.py as Flow tools (Frappe 16.60 and later, through the `flow_tools` hook).

Flow's own assistant does not need these: it calls the API functions. They are for agents made in
the desk, such as an accounting agent that may use these tools and nothing else.
"""

import functools
import inspect

from frappe.flow import ToolContext, tool

from erpnext_iran.ai import api


def _as_tool(func):
	"""A Flow tool with the function's name, arguments and docstring. Flow wants a `ctx` argument."""

	@functools.wraps(func)
	def call(*args, ctx: ToolContext, **kwargs):
		return func(*args, **kwargs)

	signature = inspect.signature(func)
	ctx = inspect.Parameter("ctx", inspect.Parameter.KEYWORD_ONLY, annotation=ToolContext)
	call.__signature__ = signature.replace(parameters=[*signature.parameters.values(), ctx])
	call.__annotations__ = {**inspect.get_annotations(func), "ctx": ToolContext}
	call.__module__ = __name__  # the flow server calls a tool back by its import path
	del call.__wrapped__
	return tool(call)


jalali_calendar = _as_tool(inspect.unwrap(api.jalali_calendar))
moadian_status = _as_tool(inspect.unwrap(api.moadian_status))
cheques_due = _as_tool(inspect.unwrap(api.cheques_due))
vat_summary = _as_tool(inspect.unwrap(api.vat_summary))
payroll_totals = _as_tool(inspect.unwrap(api.payroll_totals))
