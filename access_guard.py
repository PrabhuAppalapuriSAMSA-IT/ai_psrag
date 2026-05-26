"""
AccessGuard — Model-level field whitelisting for AI access
==========================================================
Operation access is enforced by Odoo itself (ir.model.access / ir.rule).
This layer restricts WHICH fields the AI can read or write per model.

If allowed_fields is defined for a model, ONLY those fields (plus 'id') are
returned or accepted — all others are stripped. If no rule exists for a model,
all fields pass through unrestricted.

Rules apply to ALL users including Odoo admins — no exceptions.
Rules are loaded exclusively from the Odoo psrag.access.rule model.
"""


class AccessGuard:
    def __init__(self, session=None):
        self._cfg = {}
        if session is not None:
            self._load_from_odoo(session)

    def _load_from_odoo(self, session):
        try:
            from ai_psrag.odoo_gateway import search_read
            records = search_read(
                session, 'psrag.access.rule', [], ['model_name', 'allowed_fields'], 1000,
            )
            cfg = {}
            for r in records:
                name = r.get('model_name') or ''
                raw  = r.get('allowed_fields') or ''
                fields = [f.strip() for f in raw.replace('\n', ',').split(',') if f.strip()]
                if name and fields:
                    cfg[name] = set(fields)
            self._cfg = cfg
        except Exception as exc:
            # Model not installed yet or Odoo unreachable — run unrestricted
            print(f"[AccessGuard] rules unavailable ({exc}), running unrestricted.", flush=True)
            self._cfg = {}

    def reload(self, session):
        self._load_from_odoo(session)

    def _allowed(self, model: str):
        """Return the allowed field set for this model, or None if no rule (= unrestricted)."""
        return self._cfg.get(model)

    def filter_record(self, model: str, record: dict) -> dict:
        allowed = self._allowed(model)
        if allowed is None:
            return record
        return {k: v for k, v in record.items() if k == 'id' or k in allowed}

    def filter_write_values(self, model: str, values: dict) -> tuple:
        allowed = self._allowed(model)
        if allowed is None:
            return values, set()
        safe = {k: v for k, v in values.items() if k in allowed}
        stripped = set(values.keys()) - set(safe.keys())
        return safe, stripped