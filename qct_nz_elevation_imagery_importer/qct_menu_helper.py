"""
qct_menu_helper.py

Each QCivilTools plugin copies this small helper to register itself
under the shared "QCivilTools" top-level menu without depending on a
common package (QGIS plugins are independent ZIPs).

The menu is found by object name first, then by visible title, so a QCT
plugin that built its own "QCivilTools" menu without the object name is
still reused instead of a second, duplicate menu appearing. A menu found
by title is given the standard object name so every other copy of this
helper finds it directly from then on.
"""
from qgis.PyQt.QtWidgets import QMenu

MENU_OBJECT_NAME = "QCivilToolsMenu"
MENU_TITLE = "QCivilTools"


def _clean(title):
    return (title or "").replace("&", "").strip()


def get_or_create_qct_menu(iface):
    """Return the QCivilTools QMenu, creating it in the menu bar if absent."""
    existing = find_qct_menu(iface)
    if existing:
        return existing
    menu = QMenu(MENU_TITLE, iface.mainWindow().menuBar())
    menu.setObjectName(MENU_OBJECT_NAME)
    menu_bar = iface.mainWindow().menuBar()
    help_action = None
    for action in menu_bar.actions():
        if _clean(action.text()).lower() == "help":
            help_action = action
            break
    if help_action:
        menu_bar.insertMenu(help_action, menu)
    else:
        menu_bar.addMenu(menu)
    return menu


def find_qct_menu(iface):
    """Return the existing QCivilTools QMenu or None."""
    menu_bar = iface.mainWindow().menuBar()
    for action in menu_bar.actions():
        sub = action.menu()
        if sub is not None and sub.objectName() == MENU_OBJECT_NAME:
            return sub
    for action in menu_bar.actions():
        sub = action.menu()
        if sub is not None and _clean(sub.title()) == MENU_TITLE:
            if not sub.objectName():
                sub.setObjectName(MENU_OBJECT_NAME)
            return sub
    return None


def remove_action_from_qct_menu(iface, action):
    """Remove an action; also remove the menu itself if it becomes empty."""
    menu = find_qct_menu(iface)
    if menu:
        menu.removeAction(action)
        if menu.isEmpty():
            iface.mainWindow().menuBar().removeAction(menu.menuAction())
