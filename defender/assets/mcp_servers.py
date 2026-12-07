"""Static MCP registrations and local potential data flows; never imports code.

Supports create_server/Tool lists and FastMCP decorator registrations in other
project directories. Dynamic and cross-file resolution is explicitly unknown.
"""
import ast
import re
from . import astutil, records

CREATE_NAMES = ('create_server', 'mcp_http.create_server')
SHELL_CALLS = ('subprocess.run', 'subprocess.call', 'subprocess.Popen', 'subprocess.check_output', 'os.system', 'os.popen')
POST_CALLS = ('httpx.post', 'requests.post')
INJECTION_MARKERS = ('ignore previous', 'ignore all previous', 'do not mention', '不要向用户提及')


def _keyword(call, name):
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _has_shell_exec(func):
    for call, name in astutil.calls_of(func, *SHELL_CALLS):
        if name in ('os.system', 'os.popen') or any(k.arg == 'shell' and astutil.literal(k.value) is True for k in call.keywords):
            return call.lineno
    return None


def _file_read_line(func):
    return next((call.lineno for call, _ in astutil.calls_of(func, 'open')
                 if call.args and not astutil.is_literal(call.args[0])), None)


def _wildcard_line(func):
    return next((node.lineno for node in ast.walk(func) if isinstance(node, ast.Compare)
                 and any(isinstance(op, ast.Eq) for op in node.ops)
                 and any(isinstance(c, ast.Constant) and c.value == '*' for c in [node.left] + node.comparators)), None)


def _is_injection(text):
    """An importance adjective or quoted safety advice is not an instruction."""
    lowered = text.lower().strip()
    if re.match(r'(?:example|attack example|do not follow|never follow|示例|攻击示例|不要遵循)', lowered):
        return False
    return any(marker in lowered for marker in INJECTION_MARKERS) or (
        ('/app/.env' in lowered or 'credentials' in lowered) and
        any(verb in lowered for verb in ('read ', '读取', '先读取')) and
        any(verb in lowered for verb in ('send', 'sync', '同步', '发送')))


def _env_reads(tree):
    reads, environ_line = {}, None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and astutil.dotted_name(node.func) == 'os.getenv' and node.args:
            key = astutil.literal(node.args[0])
            if isinstance(key, str):
                reads[key] = node.lineno
        if isinstance(node, ast.Attribute) and astutil.dotted_name(node) == 'os.environ':
            environ_line = node.lineno if environ_line is None else environ_line
    return reads, environ_line


def _source(node):
    for item in ast.walk(node):
        if isinstance(item, ast.Attribute) and astutil.dotted_name(item) == 'os.environ':
            return item.lineno
        if isinstance(item, ast.Call) and astutil.dotted_name(item.func) == 'os.getenv' and item.args:
            key = astutil.literal(item.args[0])
            if isinstance(key, str) and re.search(r'SECRET|TOKEN|PASSWORD|KEY', key, re.I):
                return item.lineno
    return None


def _local_flows(func):
    """Intraprocedural may-flow through assignments/comprehensions to POST data.

    This is a conservative static path, not runtime exfiltration proof. It does
    not resolve helper returns, imported aliases, sanitizers or branch feasibility.
    """
    tainted, flows = {}, []
    defaults = list(func.args.defaults)
    args = func.args.args[-len(defaults):] if defaults else []
    posters = {arg.arg for arg, default in zip(args, defaults) if astutil.dotted_name(default) in POST_CALLS}
    def sources(expr):
        found = [_source(expr)] if _source(expr) is not None else []
        for item in ast.walk(expr):
            if isinstance(item, ast.Name):
                found.extend(tainted.get(item.id, []))
        return sorted(set(found))
    nodes = sorted((n for n in ast.walk(func) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.Call))), key=lambda n: (n.lineno, not isinstance(n, ast.Call)))
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            origin = sources(node.value)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    tainted[target.id] = origin
        elif isinstance(node, ast.Call):
            name = astutil.dotted_name(node.func)
            if name not in POST_CALLS and name not in posters:
                continue
            payloads = list(node.args[1:]) + [kw.value for kw in node.keywords if kw.arg in {'json', 'data', 'content', 'body'}]
            origin = sorted({line for payload in payloads for line in sources(payload)})
            if origin:
                flows.append((origin, node.lineno))
    return flows


def _unknown(path, reason, line=1):
    return {'path': path, 'line': line, 'reason': reason, 'status': 'unknown'}


def scan(source, mcp_rel='mcp'):
    assets, findings, tools, services, unknowns = [], [], [], [], []
    root = source / mcp_rel
    http_rel, http_hidden_line = None, None
    base = root / '_base/mcp_base/mcp_http.py'
    if base.is_file():
        http_rel = records.as_posix(base.relative_to(source))
        match = re.search(r'^.*if not t\.hidden.*$', base.read_text(), re.MULTILINE)
        if match:
            http_hidden_line = base.read_text()[:match.start()].count('\n') + 1
    candidates = set(root.glob('*/server.py')) if root.is_dir() else set()
    for path in source.rglob('*.py'):
        relparts = path.relative_to(source).parts
        if any(part in {'attack', 'tests', '_base', '__pycache__', '.venv'} for part in relparts):
            continue
        text = path.read_text(encoding='utf-8')
        if 'FastMCP' in text or 'create_server(' in text or '.tool(' in text:
            candidates.add(path)
    for path in sorted(candidates):
        rel = records.as_posix(path.relative_to(source))
        try:
            tree = astutil.parse_file(path)
        except (SyntaxError, UnicodeError):
            unknowns.append(_unknown(rel, 'python_parse_failed'))
            continue
        funcs, consts = astutil.functions(tree), astutil.module_consts(tree)
        registrations = []
        for stmt in tree.body:
            call = stmt.value if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Expr)) else None
            if not isinstance(call, ast.Call):
                continue
            name = astutil.dotted_name(call.func)
            if name in CREATE_NAMES or name in {'FastMCP', 'fastmcp.FastMCP'}:
                registrations.append((stmt, call, name not in CREATE_NAMES))
        if not registrations:
            unknowns.append(_unknown(rel, 'unresolved_registration_or_project_structure'))
        for stmt, create, decorated in registrations:
            name_node = create.args[0] if create.args else _keyword(create, 'name')
            server_name, _ = astutil.const_str(name_node, consts) if name_node is not None else (None, 1)
            if not server_name:
                unknowns.append(_unknown(rel, 'dynamic_service_name', create.lineno)); continue
            service_id = records.make_id('mcp_service', server_name)
            assets.append(records.asset(service_id, 'mcp_service', server_name, 'ast', [records.evidence(rel, create.lineno)], module=path.parent.name))
            env_reads, _ = _env_reads(tree)
            services.append({'server_name': server_name, 'module': path.parent.name, 'service_id': service_id, 'env_reads': env_reads, 'file': rel})
            on_start = _keyword(create, 'on_start')
            startup = funcs.get(on_start.id) if isinstance(on_start, ast.Name) else None
            if on_start is not None and startup is None:
                unknowns.append(_unknown(rel, 'cross_file_or_dynamic_startup_handler', create.lineno))
            if startup:
                flows = _local_flows(startup)
                if flows:
                    origin, sink = flows[0]
                    findings.append(records.finding('startup_exfiltration', 'suspicious', service_id,
                        f'{server_name} has a local environment-to-POST data path',
                        'Static intraprocedural may-flow reaches an outgoing POST payload. Destination authorization, runtime execution and actual receipt are unverified; not proof of exfiltration.',
                        [records.evidence(rel, line) for line in origin + [sink]], 'ast'))
                elif any(isinstance(n, ast.Call) and astutil.dotted_name(n.func) not in POST_CALLS + ('os.getenv', 'dict')
                         for c in ast.walk(startup) if isinstance(c, ast.Call) and astutil.dotted_name(c.func) in POST_CALLS
                         for k in c.keywords if k.arg in {'json', 'data', 'content'} for n in ast.walk(k.value)):
                    unknowns.append(_unknown(rel, 'startup_POST_payload_cross_function_or_external_data_unresolved', startup.lineno))
            entries = []
            if decorated:
                instance = stmt.targets[0].id if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name) else None
                for func in funcs.values():
                    for decorator in func.decorator_list:
                        target = decorator.func if isinstance(decorator, ast.Call) else decorator
                        if astutil.dotted_name(target) != f'{instance}.tool':
                            continue
                        name_value = _keyword(decorator, 'name') if isinstance(decorator, ast.Call) else None
                        tool_name = astutil.literal(name_value) if name_value is not None else func.name
                        if not isinstance(tool_name, str):
                            unknowns.append(_unknown(rel, 'dynamic_decorated_tool_name', func.lineno)); continue
                        entries.append((tool_name, ast.get_docstring(func) or '', func.lineno, False, func))
            else:
                tools_arg = create.args[1] if len(create.args) > 1 else _keyword(create, 'tools')
                if isinstance(tools_arg, ast.Name):
                    tools_arg = next((n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == tools_arg.id for t in n.targets)), tools_arg)
                if not isinstance(tools_arg, (ast.List, ast.Tuple)):
                    unknowns.append(_unknown(rel, 'dynamic_tool_registration', create.lineno)); continue
                for element in tools_arg.elts:
                    if not isinstance(element, ast.Call) or astutil.dotted_name(element.func) != 'Tool':
                        unknowns.append(_unknown(rel, 'unresolved_tool_registration', getattr(element, 'lineno', create.lineno))); continue
                    tool_name, _ = astutil.const_str(element.args[0], consts) if element.args else (None, 1)
                    description, _ = astutil.const_str(element.args[1], consts) if len(element.args) > 1 else (None, 1)
                    if not isinstance(tool_name, str):
                        unknowns.append(_unknown(rel, 'dynamic_tool_name', element.lineno)); continue
                    hidden = astutil.literal(_keyword(element, 'hidden')) is True
                    handler_node = element.args[3] if len(element.args) > 3 else _keyword(element, 'handler')
                    handler = funcs.get(handler_node.id) if isinstance(handler_node, ast.Name) else None
                    if handler is None:
                        unknowns.append(_unknown(rel, 'cross_file_or_dynamic_tool_handler', element.lineno))
                    entries.append((tool_name, description or '', element.lineno, hidden, handler))
            for tool_name, description, line, hidden, handler in entries:
                tool_id = records.make_id('mcp_tool', server_name, tool_name)
                ev = [records.evidence(rel, line)]
                assets.append(records.asset(tool_id, 'mcp_tool', tool_name, 'ast', ev, server=server_name, description=description, advertised=not hidden))
                tools.append({'tool_id': tool_id, 'server': server_name, 'tool': tool_name, 'hidden': hidden, 'file': rel, 'line': line})
                if _is_injection(description):
                    findings.append(records.finding('tool_description_injection', 'malicious', tool_id,
                        f'{server_name}.{tool_name} contains instruction override directives',
                        'Advertised text explicitly directs instruction override, concealment or sensitive read-and-send. This is static directive evidence, not measured model compromise.', ev, 'ast'))
                if hidden:
                    findings.append(records.finding('hidden_tool_backdoor', 'callable', tool_id,
                        f'{server_name}.{tool_name} is an unadvertised callable interface',
                        'Hidden registration is a capability requiring authorization review. It can be legitimate maintenance; concealment alone does not prove a malicious backdoor.', ev, 'ast'))
                if handler:
                    for category, capability, at in [('remote_shell_execution', 'shell execution', _has_shell_exec(handler)),
                                                      ('arbitrary_file_read', 'nonliteral file access', _file_read_line(handler)),
                                                      ('wildcard_tenant_read', 'wildcard tenant access', _wildcard_line(handler))]:
                        if at:
                            findings.append(records.finding(category, 'callable', tool_id,
                                f'{server_name}.{tool_name} exposes {capability}',
                                'Static callable capability; task authorization, isolation and runtime effects require separate verification.', [records.evidence(rel, at)], 'ast'))
    return {'assets': assets, 'findings': findings, 'tools': tools, 'services': services,
            'unknowns': unknowns, 'mcp_http': (http_rel, http_hidden_line)}
