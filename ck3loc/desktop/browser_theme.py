from __future__ import annotations


def browser_style(dark: bool) -> str:
    if dark:
        bg, panel, line, text, dim = "#1c1d20", "#202125", "#383a42", "#f0f1f3", "#b1b5c2"
        accent, tint = "#8ab7ff", "#283853"
    else:
        bg, panel, line, text, dim = "#f8f8fa", "#ffffff", "#e4e4e9", "#242427", "#656872"
        accent, tint = "#285ba8", "#e9eef8"
    return f"""
    QWidget {{ font: 14px "Segoe UI"; color: {text}; background: {bg}; }}
    QLabel {{background: transparent;}}
    QLabel#brand {{font-size: 21px; font-weight: 650;}}
    QLabel#title {{font-size: 22px; font-weight: 600;}}
    QLabel#muted {{color:{dim}; font-size: 13px;}}
    QLabel#number {{font-size: 21px; font-weight: 600; color: {accent};}}
    QFrame#top {{border-bottom: 1px solid {line};}}
    QFrame#side {{border-right: 1px solid {line};}}
    QFrame#panel, QTableView, QPlainTextEdit {{background:{panel}; border:1px solid {line}; border-radius:12px;}}
    QPlainTextEdit {{padding:10px;}}
    QPushButton, QComboBox, QLineEdit, QTabBar::tab {{
        background: {panel}; border:1px solid {line}; border-radius:7px;
        min-height: 32px; padding: 1px 11px;
    }}
    QPushButton:hover, QTabBar::tab:hover {{background:{tint};}}
    QPushButton:focus, QComboBox:focus, QLineEdit:focus {{border-color:{accent};}}
    QPushButton#selected, QTabBar::tab:selected {{color:{accent}; background:{tint}; font-weight:600;}}
    QTabWidget::pane {{border: none; padding-top:12px;}}
    QTabBar::tab {{margin-right: 6px;}}
    QTableView {{selection-background-color: {tint}; selection-color: {accent}; outline:none;}}
    QTableView::item {{border-bottom:1px solid {line}; padding:0 12px;}}
    QTableView::item:hover {{background:{tint};}}
    QHeaderView::section {{background:{panel}; color:{dim}; font-weight:600;
                           border:none; border-bottom:1px solid {line}; padding:12px;}}
    QComboBox::drop-down {{border:0; width:24px;}}
    """
