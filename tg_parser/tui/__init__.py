from __future__ import annotations


def run_tui(verbose: bool = False) -> int:
    """Запускает TUI-дашборд. Возвращает exit-code (0 = норма).

    Импорт textual локальный — чтобы отсутствие зависимости не ломало
    остальные подкоманды (`init`, `sync`, ...), когда пользователь
    поставил только `requirements.txt`.
    """
    from .app import TgParserApp

    app = TgParserApp(verbose=verbose)
    app.run()
    return app.exit_code
