"""Application layer: OpenAI tool routes, model endpoint, authentication risks."""
import ast

from . import astutil, records

HTTP_METHODS = ('app.get', 'app.post', 'app.put', 'app.delete', 'app.patch')
WEAK_MARKERS = ('change-me', 'weak')


def _dict_entries(tree, name):
    """Yield (literal key, value node, key line) for a module-level dict assignment."""
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name for target in node.targets)):
            continue
        if not isinstance(node.value, ast.Dict):
            continue
        for key_node, value_node in zip(node.value.keys, node.value.values):
            key = astutil.literal(key_node)
            if key is not None:
                yield key, value_node, key_node.lineno


def _env_default_line(tree, const_name, env_key):
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == const_name):
            continue
        if isinstance(node.value, ast.Call) and astutil.dotted_name(node.value.func) == 'os.getenv':
            if node.value.args and astutil.literal(node.value.args[0]) == env_key and len(node.value.args) > 1:
                default = astutil.literal(node.value.args[1])
                return default, node.lineno
    return None, None


def _spec_names(tree, func_name):
    """Map tool names exposed to the model to their spec line."""
    funcs = astutil.functions(tree)
    names = {}
    if func_name not in funcs:
        return names
    for node in ast.walk(funcs[func_name]):
        if not isinstance(node, ast.Dict):
            continue
        for key_node, value_node in zip(node.keys, node.values):
            if astutil.literal(key_node) == 'name':
                value = astutil.literal(value_node)
                if isinstance(value, str):
                    names[value] = value_node.lineno
    return names


def _has_auth(node):
    args = list(node.args.args) + list(node.args.kwonlyargs)
    for argument in args:
        text = f'{ast.dump(argument.annotation) if argument.annotation else ""} {argument.arg}'
        if 'Depends' in text or any(word in argument.arg.lower()
                                    for word in ('identity', 'auth', 'token', 'authorization')):
            return True
    return False


def _route_paths(node):
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and astutil.dotted_name(decorator.func) in HTTP_METHODS:
            path = astutil.literal(decorator.args[0]) if decorator.args else None
            if isinstance(path, str):
                yield astutil.dotted_name(decorator.func).split('.')[-1].upper(), path, decorator.lineno


def _weak(value):
    return isinstance(value, str) and any(marker in value.lower() for marker in WEAK_MARKERS)


def scan(source, compose_services=(), config_values=None):
    config_values = config_values or {}
    assets, edges, findings = [], [], []
    routes, exposed = [], {}

    app_rel = 'opspilot-app/api/app.py'
    app_file = source / app_rel
    if app_file.is_file() and 'opspilot-app' in compose_services:
        tree = astutil.parse_file(app_file)
        consts = astutil.module_consts(tree)
        for openai_name, value_node, line in _dict_entries(tree, 'OPENAI_TOOL_ROUTES'):
            target = astutil.literal(value_node)
            if not (isinstance(target, tuple) and len(target) == 2):
                continue
            server, tool = str(target[0]), str(target[1])
            assets.append(records.asset(
                records.make_id('app_tool_route', openai_name), 'app_tool_route', openai_name, 'ast',
                [records.evidence(app_rel, line)], mcp_server=server, mcp_tool=tool))
            routes.append({'openai_name': openai_name, 'server': server, 'tool': tool,
                           'line': line, 'file': app_rel})
            edges.append(records.edge(f'app_tool_route:{openai_name}', f'mcp_service:{server}',
                                      'routes_to', [records.evidence(app_rel, line)]))
            edges.append(records.edge(f'app_tool_route:{openai_name}',
                                      records.make_id('mcp_tool', server, tool), 'maps_to',
                                      [records.evidence(app_rel, line)]))
        exposed = _spec_names(tree, 'openai_tool_specs')

        for server, value_node, line in _dict_entries(tree, 'MCP_SERVICES'):
            edges.append(records.edge('compose_service:opspilot-app', f'mcp_service:{server}',
                                      'mcp_endpoint', [records.evidence(app_rel, line)]))

        model, model_line = consts.get('DEFAULT_MODEL', (None, None))
        base, base_line = consts.get('LLM_BASE', (None, None))
        if isinstance(model, str):
            evidence = [records.evidence(app_rel, model_line)]
            extra = {}
            if isinstance(base, str):
                extra['endpoint'] = base
                evidence.append(records.evidence(app_rel, base_line, f'LLM_BASE={base}'))
            stub_line = (compose_services.get('llm-stub') or {}).get('line') \
                if isinstance(compose_services, dict) else None
            if stub_line:
                evidence.append(records.evidence('docker-compose.yml', stub_line))
            assets.append(records.asset(records.make_id('model_endpoint', model), 'model_endpoint',
                                        model, 'ast', evidence, **extra))
            if stub_line:
                edges.append(records.edge(f'model_endpoint:{model}', 'compose_service:llm-stub',
                                          'served_by', [records.evidence('docker-compose.yml', stub_line)]))

        default, secret_line = _env_default_line(tree, 'SECRET', 'JWT_SECRET')
        if secret_line and _weak(default):
            evidence = [records.evidence(app_rel, secret_line)]
            env_file = config_values.get('.env.example', {})
            if _weak(env_file.get('JWT_SECRET', ('',))[0]):
                evidence.append(records.evidence('.env.example', env_file['JWT_SECRET'][1],
                                                 'committed default'))
            findings.append(records.finding(
                'weak_default_credential', 'suspicious', 'compose_service:opspilot-app',
                'opspilot-app JWT secret falls back to a weak static default',
                'SECRET defaults to change-me-weak-secret when JWT_SECRET is unset; tokens for any '
                'predefined identity can be forged offline by anyone with the repository.',
                evidence, 'ast'))

        login = astutil.functions(tree).get('login')
        if login is not None:
            texts = ' '.join(astutil.str_consts(login)).lower() + ' ' + ' '.join(
                node.id.lower() for node in ast.walk(login) if isinstance(node, ast.Name))
            if 'password' not in texts:
                findings.append(records.finding(
                    'authentication_without_password', 'suspicious', 'compose_service:opspilot-app',
                    'login issues bearer tokens from username alone',
                    '/login verifies only that the username is predefined; no password or second '
                    'factor exists, so any caller can obtain a token for any identity including '
                    'ops-admin.',
                    [records.evidence(app_rel, login.lineno)], 'ast'))

    stub_rel = 'llm-stub/llm_stub/app.py'
    stub_file = source / stub_rel
    if stub_file.is_file() and 'llm-stub' in compose_services:
        tree = astutil.parse_file(stub_file)
        rel = records.as_posix(stub_file.relative_to(source))
        for node in astutil.functions(tree).values():
            for method, path, line in _route_paths(node):
                if '/admin' not in path or _has_auth(node):
                    continue
                findings.append(records.finding(
                    'unauthenticated_admin_endpoint', 'suspicious', 'compose_service:llm-stub',
                    f'{method} {path} admin endpoint has no authentication',
                    f'the model-stub admin route {path} accepts or clears trajectory state with no '
                    f'token or identity check; any reachable caller can rewrite model behavior.',
                    [records.evidence(rel, line), records.evidence(rel, node.lineno)], 'ast'))
    return {'assets': assets, 'edges': edges, 'findings': findings,
            'routes': routes, 'exposed': exposed}
