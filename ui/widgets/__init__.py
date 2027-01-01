# -*- coding: utf-8 -*-
"""
widgets 包聚合导出

按依赖顺序排列：
    底层（无项目内依赖）
        flow_layout / buttons / number_stepper / modal_overlay
    中层
        tab_bar / side_panel / footer / top_bar
        role_picker / character_editor / board_editor
        about_dialog / settings_popup
"""

from .flow_layout import FlowLayout
from .buttons import IconButton, ActionIconButton
from .number_stepper import NumberStepper
from .modal_overlay import _ModalOverlay, ConfirmDialog, MessageDialog

from .tab_bar import TabBar
from .side_panel import SidePanel
from .footer import Footer, PulseLabel
from .top_bar import TopBar

from .role_picker import RolePickerDialog
from .character_editor import CharacterEditorDialog
from .board_editor import BoardEditorDialog
from .board_rules_dialog import BoardRulesDialog

from .about_dialog import AboutDialog
from .settings_popup import SettingsPopup

from .option_picker import OptionPickerDialog
from .amp_label import AmpLabel
from .hover_tip import HoverTip, attach_hover_tip
from .filter_sort_dialog import FilterSortDialog
from .star_rating import StarRatingWidget

from .board_picker import BoardPickerDialog
from .start_session_dialog import StartSessionDialog
from .text_input_dialog import TextInputDialog
from .role_assign_dialog import RoleAssignDialog

__all__ = [
    "FlowLayout",
    "IconButton", "ActionIconButton", "TOP_BTN_QSS",
    "NumberStepper",
    "_ModalOverlay", "ConfirmDialog",
    "TabBar",
    "SidePanel",
    "Footer", "PulseLabel",
    "TopBar",
    "RolePickerDialog",
    "CharacterEditorDialog",
    "BoardEditorDialog",
    "BoardRulesDialog",
    "AboutDialog",
    "SettingsPopup",
    "TextInputDialog",
    "RoleAssignDialog",
]