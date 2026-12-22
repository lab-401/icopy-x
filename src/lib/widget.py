##########################################################################
# Required Notice: Copyright ETOILE401 SAS (http://www.lab401.com)
#
# Initial author: ETOILE401 SAS & https://github.com/quantum-x/ as of April 16, 2026
#
# Since this date, each contribution is under the copyright of its respective author.
#
# Copyright of each contribution is tracked by the Git history. See the output of git shortlog -nse for a full list or git log --pretty=short --follow <path/to/sourcefile> |git shortlog -ne to track a specific file.
#
# A mailmap is maintained to map author and committer names and email addresses to canonical names and email addresses.
# If by accident a copyright was removed from a file and is not directly deducible from the Git history, please submit a PR.
#
#
# This software is licensed under the PolyForm Noncommercial License 1.0.0.
# You may not use this software for commercial purposes.
#
# A copy of the license is available at:
# https://polyformproject.org/licenses/noncommercial/1.0.0
#
# This entire header "Required Notice" must remain in place.
##########################################################################

"""UI widgets — ListView, BigTextListView, Toast, BatteryBar, createTag.

Reconstructed from widget.so (642KB, 9 classes, 148 methods) with
rendering behavior verified via QEMU screenshots of the original v1.0.90
firmware.  Every pixel coordinate, color, and canvas tag matches the
specification in docs/UI_SPEC.md.

This file will eventually contain ALL widget classes; for now it provides
the ListView (most-used widget), BigTextListView, Toast, BatteryBar,
PageIndicator, ConsoleView, InputMethods, KeyboardInput, and the
createTag utility that all widgets share.
"""

import math
import logging
import unicodedata
from typing import List, Optional, Callable

from lib._constants import (
    SCREEN_W,
    SCREEN_H,
    CONTENT_Y0,
    CONTENT_Y1,
    LIST_ITEM_H,
    LIST_ITEMS_PER_PAGE,
    LIST_TEXT_X_NO_ICON,
    LIST_TEXT_X_WITH_ICON,
    LIST_TEXT_ANCHOR,
    SELECT_BG,
    SELECT_OUTLINE,
    SELECT_OUTLINE_WIDTH,
    SELECT_TEXT_COLOR,
    NORMAL_TEXT_COLOR,
    CHECK_COLOR,
    CHECK_BOX_SIZE,
    CHECK_BOX_MARGIN_RIGHT,
    CHECK_COLOR_UNCHECKED_BORDER,
    CHECK_COLOR_CHECKED_BORDER,
    CHECK_COLOR_CHECKED_FILL,
    CHECK_INNER_INSET,
    PROGRESS_X,
    PROGRESS_Y,
    PROGRESS_W,
    PROGRESS_H,
    PROGRESS_BG,
    PROGRESS_FG,
    COLOR_ACCENT,
    PROGRESS_MSG_X,
    PROGRESS_MSG_Y,
    PROGRESS_MSG_ANCHOR,
    PROGRESS_MSG_COLOR,
    # Toast constants
    TOAST_MASK_CENTER,
    TOAST_MASK_FULL,
    TOAST_MASK_TOP_CENTER,
    TOAST_DEFAULT_MODE,
    TOAST_BG,
    TOAST_BORDER,
    TOAST_TEXT_COLOR,
    TOAST_MARGIN,
    TOAST_H,
    TOAST_CENTER_Y,
    FONT_TOAST,
    # Battery constants
    BATTERY_X,
    BATTERY_Y,
    BATTERY_W,
    BATTERY_H,
    BATTERY_OUTLINE_COLOR,
    BATTERY_OUTLINE_WIDTH,
    BATTERY_PIP_X0,
    BATTERY_PIP_Y0,
    BATTERY_PIP_X1,
    BATTERY_PIP_Y1,
    BATTERY_PIP_COLOR,
    BATTERY_PIP_WIDTH,
    BATTERY_FILL_X0,
    BATTERY_FILL_Y0,
    BATTERY_FILL_Y1,
    BATTERY_FILL_MAX_W,
    BATTERY_COLOR_HIGH,
    BATTERY_COLOR_MED,
    BATTERY_COLOR_LOW,
    BATTERY_COLOR_CHARGING,
    BATTERY_THRESHOLD_HIGH,
    BATTERY_THRESHOLD_LOW,
    # PageIndicator constants
    PAGE_INDICATOR_COLOR,
    CONTENT_H,
    # Icon recolor
    ICON_RECOLOR_NORMAL,
    ICON_RECOLOR_SELECTED,
    # ConsoleView constants
    CONSOLE_TEXT_COLOR,
    FONT_CONSOLE,
    # InputMethods constants
    INPUT_BG_COLOR,
    INPUT_DATA_COLOR,
    INPUT_HIGHLIGHT_COLOR,
)
from lib import resources

try:  # tkinter is optional: headless tests drive the widgets with MockCanvas
    from tkinter import TclError as _TclError
except Exception:  # pragma: no cover - no Tk available
    class _TclError(Exception):
        """Stand-in so the guards below stay importable without tkinter."""

logger = logging.getLogger(__name__)


# =====================================================================
# Tag utility
# =====================================================================

def createTag(obj, tag):
    """Generate a unique canvas tag string.

    Format: ``'ID:{classname}-{id(obj)}:{tag}'``

    Every widget instance uses this to create per-instance canvas tags so
    that multiple widgets of the same class can coexist without interfering.

    Args:
        obj: The widget instance.
        tag: Suffix string (e.g. ``'bg'``, ``'text'``, ``'icon'``).

    Returns:
        A unique tag string like ``'ID:ListView-140234567890:bg'``.
    """
    return f"ID:{type(obj).__name__}-{id(obj)}:{tag}"


# =====================================================================
# Text fitting utility
# =====================================================================

# Single-character horizontal ellipsis ('…').  Used as the truncation
# marker so a clipped label still costs only one glyph of width.
TEXT_ELLIPSIS = '…'


def fit_text(text, max_px, base_font_size, min_font_size, measure_fn):
    """Fit a single-line label into ``max_px`` pixels.

    Longer-than-English strings (French translations, proxmark/system
    text) overflow the fixed title and button zones on the 240px display.
    This helper mirrors the device's own toast auto-shrink, applied to
    single-line labels:

    1. If the text already fits at ``base_font_size``, return it unchanged.
    2. Otherwise shrink the font one point at a time toward
       ``min_font_size`` and return the largest size that still fits.
    3. If the text is *still* too wide at ``min_font_size``, drop
       characters from the end and append a single-character ellipsis
       ('…') until it fits — truncation is the last resort, after
       shrinking.

    The pixel measurement is injected as
    ``measure_fn(text, font_size) -> int`` so the helper is unit-testable
    without a live Tk canvas (in production the caller passes a wrapper
    around ``tkinter.font.Font.measure``).

    Args:
        text: The label string.
        max_px: Available width in pixels.
        base_font_size: Preferred (largest) font size.
        min_font_size: Smallest font size to shrink to before truncating.
        measure_fn: Callable ``(text, font_size) -> pixel_width``.

    Returns:
        ``(fitted_text, font_size)`` — the possibly-truncated text and the
        font size it should be drawn at.
    """
    base_font_size = int(base_font_size)
    # Never shrink *up*: the floor is clamped to the base size so that a
    # caller passing min > base still behaves sensibly (no shrinking).
    floor = min(int(min_font_size), base_font_size)

    if not text:
        return text, base_font_size

    # 1 + 2: find the largest size in [floor, base] whose width fits.
    size = base_font_size
    while size > floor and measure_fn(text, size) > max_px:
        size -= 1

    if measure_fn(text, size) <= max_px:
        return text, size

    # 3: still overflowing at the floor — ellipsis-truncate from the end.
    ellipsis = TEXT_ELLIPSIS
    truncated = text
    while truncated and measure_fn(truncated + ellipsis, size) > max_px:
        truncated = truncated[:-1]
    if not truncated:
        # Not even one character plus the ellipsis fits; show the marker
        # alone rather than an empty string.
        return ellipsis, size
    return truncated + ellipsis, size


# =====================================================================
# ListView
# =====================================================================

class ListView:
    """Scrollable list of text items with selection highlighting.

    This is the primary navigation widget on the iCopy-X.  Every menu,
    every type list, and every settings screen uses it.

    Rendering contract (must match original firmware pixel-perfect):

    1. ``show()`` or selection change clears previous items via tag.
    2. Visible page = ``selection // items_per_page``.
    3. Each visible item is drawn at ``y = self._y + i * item_height``
       where *i* is the item's index within the current page.
    4. Selected item gets a highlight rectangle
       ``(0, y, 240, y + item_height)`` with ``fill=#EEEEEE``,
       ``outline=black``, ``width=0``.
    5. Page indicators (arrows) are drawn when multiple pages exist.
    """

    def __init__(self, canvas, xy=None, items=None,
                 text_size=13, item_height=LIST_ITEM_H):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            xy: ``(x, y)`` top-left position.  Defaults to ``(0, CONTENT_Y0)``.
            items: Initial item list (optional).
            text_size: Font size for item text (default 13).
            item_height: Height per item in pixels (default 40).
        """
        if xy is None:
            xy = (0, CONTENT_Y0)

        self._canvas = canvas
        self._x = xy[0]
        self._y = xy[1]
        self._width = SCREEN_W
        self._height = 0  # computed from items_per_page * item_height
        self._item_height = item_height
        self._text_size = text_size

        # Item storage
        self._items: List[str] = []

        # Selection / pagination
        self._selection = 0
        self._page = 0
        self._max_display = LIST_ITEMS_PER_PAGE  # default items per page (5)

        # Appearance
        self._select_bg_color = SELECT_BG
        self._title_color = NORMAL_TEXT_COLOR
        self._image_color = None

        # Page mode
        self._page_mode = False

        # Icons: parallel list, None = no icon for that index
        self._icons: List[Optional[str]] = []
        self._icon_images: dict = {}

        # Callbacks
        self._on_page_change: Optional[Callable] = None
        self._on_selection_change: Optional[Callable] = None

        # Visibility
        self._showing = False

        # Canvas tags — unique per instance via createTag
        self._uid = createTag(self, '')
        self._tag_bg = createTag(self, 'bg')
        self._tag_text = createTag(self, 'text')
        self._tag_icon = createTag(self, 'icon')
        self._tag_arrow_up = createTag(self, 'arrow_up')
        self._tag_arrow_down = createTag(self, 'arrow_down')

        # Initialise with provided items
        if items:
            self._items = list(items)

    # -----------------------------------------------------------------
    # Item management
    # -----------------------------------------------------------------

    def setItems(self, items: list):
        """Replace all items.  Resets selection to 0 and redraws."""
        self._items = list(items)
        self._selection = 0
        self._page = 0
        if self._showing:
            self._redraw()

    def addItem(self, item: str):
        """Append a single item."""
        self._items.append(item)
        if self._showing:
            self._redraw()

    def setItemHeight(self, h: int):
        """Set row height in pixels."""
        self._item_height = h

    def setItemWidth(self, w: int):
        """Set item width (full-width highlight rect uses this)."""
        self._width = w

    def setDisplayItemMax(self, n: int):
        """Override the items-per-page count."""
        self._max_display = n

    def setUI(self, x: int, y: int, w: int, h: int):
        """Set position and dimensions."""
        self._x = x
        self._y = y
        self._width = w
        self._height = h
        self._max_display = h // self._item_height if self._item_height else 4

    # -----------------------------------------------------------------
    # Selection
    # -----------------------------------------------------------------

    def next(self):
        """Move selection down.  Wraps to start at end."""
        if not self._items:
            return
        old_sel = self._selection
        old_page = self._page

        if self._selection >= len(self._items) - 1:
            # Wrap to beginning
            self._selection = 0
            self._page = 0
        else:
            self._selection += 1
            self._page = self._selection // self._max_display

        if old_page != self._page and self._on_page_change:
            self._on_page_change(self._page)

        if old_sel != self._selection:
            if self._on_selection_change:
                self._on_selection_change(self._selection)
            if self._showing:
                if old_page == self._page:
                    self._update_highlight(old_sel, self._selection)
                else:
                    self._redraw()

    def prev(self):
        """Move selection up.  Wraps to end at beginning."""
        if not self._items:
            return
        old_sel = self._selection
        old_page = self._page

        if self._selection <= 0:
            # Wrap to end
            self._selection = len(self._items) - 1
            self._page = self._selection // self._max_display
        else:
            self._selection -= 1
            self._page = self._selection // self._max_display

        if old_page != self._page and self._on_page_change:
            self._on_page_change(self._page)

        if old_sel != self._selection:
            if self._on_selection_change:
                self._on_selection_change(self._selection)
            if self._showing:
                if old_page == self._page:
                    self._update_highlight(old_sel, self._selection)
                else:
                    self._redraw()

    def selection(self) -> int:
        """Get current selection index (0-based)."""
        return self._selection

    def getSelection(self) -> Optional[str]:
        """Get selected item text."""
        if 0 <= self._selection < len(self._items):
            return self._items[self._selection]
        return None

    def setSelection(self, idx: int):
        """Set selection to a specific index."""
        if not self._items:
            return
        idx = max(0, min(idx, len(self._items) - 1))
        old_sel = self._selection
        old_page = self._page
        self._selection = idx
        self._page = idx // self._max_display

        if old_page != self._page and self._on_page_change:
            self._on_page_change(self._page)
        if old_sel != self._selection and self._on_selection_change:
            self._on_selection_change(self._selection)
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Appearance
    # -----------------------------------------------------------------

    def setupSelectBG(self, color: str = SELECT_BG):
        """Set selection highlight color."""
        self._select_bg_color = color

    def setTitleColor(self, color: str):
        """Set text color for all (non-selected) items."""
        self._title_color = color

    def setImageColor(self, color: str):
        """Set icon tint color."""
        self._image_color = color

    # -----------------------------------------------------------------
    # Pagination
    # -----------------------------------------------------------------

    def setPageModeEnable(self, enable: bool):
        """Enable/disable page mode."""
        self._page_mode = enable

    def getPageCount(self) -> int:
        """Get total number of pages."""
        if not self._items or self._max_display <= 0:
            return 0
        return math.ceil(len(self._items) / self._max_display)

    def getPagePosition(self) -> int:
        """Get current page number (0-based)."""
        return self._page

    def getPagePositionFromItem(self, item_idx: int) -> int:
        """Compute which page contains *item_idx*."""
        if self._max_display <= 0:
            return 0
        return item_idx // self._max_display

    def getItemCountOnPage(self, page: int) -> int:
        """Count items on given page."""
        start = page * self._max_display
        end = min(start + self._max_display, len(self._items))
        return max(0, end - start)

    def getItemIndexInPage(self, item_idx: int) -> int:
        """Get position of item within its page (0-based)."""
        return item_idx % self._max_display

    def isItemPositionInPage(self, item_idx: int) -> bool:
        """Check if item is on the currently displayed page."""
        start = self._page * self._max_display
        end = start + self._max_display
        return start <= item_idx < end

    def goto_page(self, page: int):
        """Jump to a specific page."""
        max_page = self.getPageCount() - 1
        if max_page < 0:
            return
        page = max(0, min(page, max_page))
        self._page = page
        self._selection = page * self._max_display
        if self._showing:
            self._redraw()

    def goto_first_page(self):
        """Jump to page 0."""
        self.goto_page(0)

    def goto_last_page(self):
        """Jump to the last page."""
        self.goto_page(self.getPageCount() - 1)

    # -----------------------------------------------------------------
    # Icons
    # -----------------------------------------------------------------

    def setIcons(self, icons: list):
        """Set icon names for items (parallel list).

        Each entry is either an icon name string (e.g. ``'1'``, ``'sleep'``)
        or ``None`` for no icon.  Icons are drawn at x=15 centered in the
        40px left zone; text shifts to x=50 when an icon is present.
        """
        self._icons = list(icons)
        self._icon_images.clear()
        try:
            from lib import images
            for name in self._icons:
                if name is None:
                    continue
                # Normal: dark icons on light bg
                # Ground truth: main_page_1_3_1.png — icons are dark grey
                normal_key = (name, 'normal')
                if normal_key not in self._icon_images:
                    img = images.load(name, rgb=ICON_RECOLOR_NORMAL)
                    if img is not None:
                        self._icon_images[normal_key] = img
                # Selected: black icons on highlight bg
                selected_key = (name, 'selected')
                if selected_key not in self._icon_images:
                    img = images.load(name, rgb=ICON_RECOLOR_SELECTED)
                    if img is not None:
                        self._icon_images[selected_key] = img
        except ImportError:
            logger.warning("lib.images not available - icons will not be shown")
        except Exception as e:
            logger.error(f"Error loading icons: {e}")

        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Callbacks
    # -----------------------------------------------------------------

    def setOnPageChangeCall(self, callback):
        """Register callback(page_number) for page changes."""
        self._on_page_change = callback

    def setOnSelectionChangeCall(self, callback):
        """Register callback(selection_index) for selection changes."""
        self._on_selection_change = callback

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Render the list to the canvas."""
        self._showing = True
        self._redraw()

    def hide(self):
        """Remove list from canvas."""
        self._showing = False
        self._delete_all()

    def isShowing(self) -> bool:
        """Check if currently displayed."""
        return self._showing

    # -----------------------------------------------------------------
    # Text updates
    # -----------------------------------------------------------------

    def drawStr(self, idx: int, text: str, color: str = None):
        """Update text of a specific item."""
        if 0 <= idx < len(self._items):
            self._items[idx] = text
            if self._showing:
                self._redraw()

    def drawMulti(self, texts: list):
        """Update multiple items at once."""
        self._items = list(texts)
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Internal rendering
    # -----------------------------------------------------------------

    def _delete_all(self):
        """Delete all canvas items belonging to this ListView."""
        self._canvas.delete(self._tag_bg)
        self._canvas.delete(self._tag_text)
        self._canvas.delete(self._tag_icon)
        self._canvas.delete(self._tag_arrow_up)
        self._canvas.delete(self._tag_arrow_down)

    def _redraw(self):
        """Clear and redraw the entire list view for the current page."""
        if not self._showing:
            return
        self._delete_all()
        self._draw_items()
        self._draw_page_indicators()

    def _update_highlight(self, old_idx, new_idx):
        """Move selection highlight in-place (no delete/recreate).

        Only changes fill colors on the old and new selection rows.
        Much faster than _redraw() — eliminates visible flash.
        """
        page_start = self._page * self._max_display

        # Find all bg rectangles and text items by tag
        bg_items = self._canvas.find_withtag(self._tag_bg)
        text_items = self._canvas.find_withtag(self._tag_text)

        # Delete old highlight rect and recreate for new position
        self._canvas.delete(self._tag_bg)

        # Draw new highlight
        new_rel = new_idx - page_start
        new_y = self._y + (new_rel * self._item_height)
        self._canvas.create_rectangle(
            0, new_y,
            SCREEN_W, new_y + self._item_height,
            fill=self._select_bg_color,
            outline=SELECT_OUTLINE,
            width=SELECT_OUTLINE_WIDTH,
            tags=self._tag_bg,
        )
        # Send highlight behind text/icons
        self._canvas.tag_lower(self._tag_bg)

        # Update text colors
        old_rel = old_idx - page_start
        page_end = min(page_start + self._max_display, len(self._items))

        for text_id in text_items:
            try:
                coords = self._canvas.coords(text_id)
                if not coords:
                    continue
                ty = coords[1]
                # Determine which row this text belongs to
                row = int((ty - self._y) / self._item_height)
                abs_idx = page_start + row
                if abs_idx == new_idx:
                    self._canvas.itemconfig(text_id, fill=SELECT_TEXT_COLOR)
                elif abs_idx == old_idx:
                    self._canvas.itemconfig(text_id, fill=self._title_color)
            except Exception:
                pass

    def _draw_items(self):
        """Draw all visible items for the current page."""
        if not self._items:
            return

        page_start = self._page * self._max_display
        page_end = min(page_start + self._max_display, len(self._items))
        font_spec = resources.get_font(self._text_size)

        for abs_idx in range(page_start, page_end):
            rel_idx = abs_idx - page_start
            y_pos = self._y + (rel_idx * self._item_height)
            is_selected = (abs_idx == self._selection)

            # --- Selection highlight rectangle ---
            if is_selected:
                self._canvas.create_rectangle(
                    0, y_pos,
                    SCREEN_W, y_pos + self._item_height,
                    fill=self._select_bg_color,
                    outline=SELECT_OUTLINE,
                    width=SELECT_OUTLINE_WIDTH,
                    tags=self._tag_bg,
                )
                text_color = SELECT_TEXT_COLOR
            else:
                text_color = self._title_color

            # --- Icon ---
            has_icon = (abs_idx < len(self._icons) and
                        self._icons[abs_idx] is not None)
            icon_drawn = False

            if has_icon:
                icon_name = self._icons[abs_idx]
                color_key = 'selected' if is_selected else 'normal'
                img_key = (icon_name, color_key)
                photo = self._icon_images.get(img_key)
                if photo is not None:
                    icon_cy = y_pos + self._item_height // 2
                    self._canvas.create_image(
                        self._x + LIST_TEXT_X_NO_ICON, icon_cy,
                        image=photo,
                        anchor='center',
                        tags=self._tag_icon,
                    )
                    icon_drawn = True

            # --- Item text ---
            text_x = (LIST_TEXT_X_WITH_ICON if icon_drawn
                      else LIST_TEXT_X_NO_ICON)
            text_y = y_pos + self._item_height // 2

            self._canvas.create_text(
                text_x, text_y,
                text=self._items[abs_idx],
                fill=text_color,
                font=font_spec,
                anchor=LIST_TEXT_ANCHOR,
                tags=self._tag_text,
            )

    def _draw_page_indicators(self):
        """Page indicators — disabled.

        The real device does NOT show up/down arrows in ListViews.
        Pagination is indicated only by the page counter in the title bar
        (e.g. "Main Page 1/3"). Arrows removed to match real device.
        [Source: real device screenshots show no arrows]
        """
        pass


# =====================================================================
# BigTextListView
# =====================================================================

class BigTextListView:
    """ListView variant for displaying large text blocks.

    Simpler than ListView -- no pagination, no multi-item selection.
    Used for warning screens, instruction text, etc.
    """

    def __init__(self, canvas, xy=None, text_size=13):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas).
            xy: ``(x, y)`` top-left position.  Defaults to ``(0, CONTENT_Y0)``.
            text_size: Font size for text.
        """
        if xy is None:
            xy = (0, CONTENT_Y0)
        self._canvas = canvas
        self._x = xy[0]
        self._y = xy[1]
        self._text_size = text_size
        self._text = ''
        self._tag_text = createTag(self, 'text')

    def drawStr(self, text: str):
        """Display a single large text string."""
        self._text = text
        self._canvas.delete(self._tag_text)
        self._canvas.create_text(
            self._x + LIST_TEXT_X_NO_ICON,
            self._y + 10,
            text=text,
            fill=NORMAL_TEXT_COLOR,
            font=resources.get_font(self._text_size),
            anchor='nw',
            width=SCREEN_W - 2 * LIST_TEXT_X_NO_ICON,
            tags=self._tag_text,
        )

    def selection(self) -> int:
        """Always returns 0 (no multi-item selection)."""
        return 0

    def hide(self):
        """Remove text from canvas."""
        self._canvas.delete(self._tag_text)


# =====================================================================
# ProgressBar
# =====================================================================

class ProgressBar:
    """Progress bar at FIXED position (20,100)->(220,120).

    Background ``#eeeeee``, fill ``#1C6AEB``.  Used by Read, Write,
    Update, and AutoCopy activities to show operation progress.

    Rendering contract (matches original firmware pixel-perfect):

    1. Background rect: ``(x, y, x+width, y+height)`` fill ``#eeeeee``
    2. Fill rect: ``(x, y, x+fill_width, y+height)`` fill ``#1C6AEB``
       where ``fill_width = (progress / max) * width``
    3. Message text: ``(x + width//2, y - 2)`` anchor ``'s'``
       fill ``#1C6AEB``
    4. Percentage text: centered on bar, e.g. ``"50%"``
    5. Tags: ``{uid}:bg``, ``{uid}:fill``, ``{uid}:msg``, ``{uid}:pct``
    """

    def __init__(self, canvas, x=PROGRESS_X, y=PROGRESS_Y,
                 width=PROGRESS_W, height=PROGRESS_H, max_v=100):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge of the progress bar (default 20).
            y: Top edge of the progress bar (default 100).
            width: Width in pixels (default 200).
            height: Height in pixels (default 20).
            max_v: Maximum value (default 100).
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._width = width
        self._height = height
        self._max = max(1, max_v)
        self._progress = 0
        self._message = ''
        self._timer = ''
        self._showing = False

        self._anim_id = 0      # Monotonic counter to cancel stale animations
        self._after_ids = set()
        self._dead = False     # canvas was destroyed under us — terminal

        # Canvas tags — unique per instance via createTag
        self._tag_bg = createTag(self, 'bg')
        self._tag_fill = createTag(self, 'fill')
        self._tag_msg = createTag(self, 'msg')
        self._tag_timer = createTag(self, 'timer')
        self._tag_pct = createTag(self, 'pct')

    # -----------------------------------------------------------------
    # Value management
    # -----------------------------------------------------------------

    def setMax(self, max_val: int):
        """Set maximum value (clamped to >= 1)."""
        self._max = max(1, max_val)
        if self._progress > self._max:
            self._progress = self._max
        if self._showing:
            self._redraw()

    def getMax(self) -> int:
        """Get maximum value."""
        return self._max

    def setProgress(self, value: int):
        """Set progress with smooth animation (clamped 0-max).

        Animation strategy (keeps max duration <= 300ms):
        - Gap < 10: step by 1 at 15ms intervals (max 135ms)
        - Gap >= 10: step by ceil(gap/10) at 15ms intervals (10 steps = 150ms)
        Uses canvas.after() to avoid blocking the UI thread.
        """
        target = max(0, min(value, self._max))
        if not self._showing or target == self._progress:
            self._progress = target
            return
        self._animate_to(target)

    def _setProgressImmediate(self, value: int):
        """Set progress instantly without animation (for internal use)."""
        self._progress = max(0, min(value, self._max))
        if self._showing:
            self._redraw()

    def _animate_to(self, target):
        """Smoothly step progress from current to target.

        Uses at most 10 animation frames at 15ms each (150ms total).
        canvas.after() schedules steps on the Tk event loop — non-blocking.
        Each call increments _anim_id so stale animations from prior
        setProgress() calls are silently discarded.
        """
        self._anim_id += 1
        my_id = self._anim_id

        gap = abs(target - self._progress)
        if gap == 0:
            return
        step = math.ceil(gap / 10) if gap >= 10 else 1
        direction = 1 if target > self._progress else -1
        step = step * direction

        def _step():
            # Stale animation — a newer setProgress() superseded us
            if my_id != self._anim_id:
                return
            if not self._canvas_alive():
                self._kill()
                return
            if not self._showing:
                self._progress = target
                return
            remaining = target - self._progress
            if (direction > 0 and remaining > 0) or \
               (direction < 0 and remaining < 0):
                # Don't overshoot
                if abs(remaining) <= abs(step):
                    self._progress = target
                else:
                    self._progress += step
                self._redraw()
                if self._progress != target and self._canvas:
                    self._schedule(15, _step)
            else:
                self._progress = target
                self._redraw()
        _step()

    def complete(self, callback=None):
        """Animate to 100% (max) then call optional callback.

        Useful for operations that finish and want a visual completion
        animation before transitioning to the next screen.
        """
        if not self._canvas_alive():
            # The screen is gone: never fire the transition callback.
            self._kill()
            return
        if not self._showing or self._progress == self._max:
            self._progress = self._max
            if self._showing:
                self._redraw()
            # _redraw() makes the bar terminal when the canvas refuses to draw
            # (see _canvas_alive). The transition must not follow it onto a
            # screen that no longer exists - the caller is tearing down.
            self._dispatch(callback)
            return
        # Calculate animation time: at most 10 steps * 15ms = 150ms + 50ms buffer
        gap = self._max - self._progress
        steps = min(gap, 10)
        delay = steps * 15 + 50

        self._animate_to(self._max)

        if not callback:
            return
        if self._canvas and self._showing:
            self._schedule(delay, callback)
        else:
            self._dispatch(callback)

    def getProgress(self) -> int:
        """Get current progress."""
        return self._progress

    def increment(self, amount: int = 1):
        """Add to progress (clamped at max)."""
        self.setProgress(self._progress + amount)

    def decrement(self, amount: int = 1):
        """Subtract from progress (clamped at 0)."""
        self.setProgress(self._progress - amount)

    # -----------------------------------------------------------------
    # Message
    # -----------------------------------------------------------------

    def setMessage(self, msg: str):
        """Set action text above bar at (x + width//2, y - 2), anchor='s', color=#1C6AEB."""
        self._message = msg
        if self._showing:
            self._redraw()

    def setTimer(self, timer_text: str):
        """Set timer text above the message line.

        Ground truth (read_tag_reading_2.png): timer line "01'08''"
        renders above the action line "ChkDIC...0/32keys".
        Position: (x + width//2, y - 18), anchor='s', color=#1C6AEB.
        """
        self._timer = timer_text
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Draw bar + message on canvas."""
        self._showing = True
        self._redraw()

    def hide(self):
        """Remove from canvas. Safe after the canvas is gone."""
        self._showing = False
        for tag in (self._tag_bg, self._tag_fill, self._tag_msg,
                    self._tag_timer, self._tag_pct):
            try:
                self._canvas.delete(tag)
            except _TclError:
                self._kill()
                return

    def _schedule(self, delay, callback):
        """Track owned timers so disposal can cancel them before canvas teardown."""
        if not self._canvas_alive():
            self._kill()
            return
        timer_id = None

        def _run():
            # Tk delivers a timer even when after_cancel() failed on a dying
            # widget, so the state has to be rechecked here, not only when the
            # timer was scheduled.
            self._after_ids.discard(timer_id)
            self._dispatch(callback)

        try:
            timer_id = self._canvas.after(delay, _run)
        except _TclError:
            self._kill()
            return
        self._after_ids.add(timer_id)

    def _dispatch(self, callback):
        """Run *callback* only while the bar can still act on it.

        Every widget callback goes through here. A rendering failure or a
        teardown makes the bar terminal (see _kill), and a transition must not
        follow it onto a screen that is going away - whether it is dispatched
        right now or from a timer that was queued before that happened.
        """
        if not self._canvas_alive():
            # A delivery landing on a dead bar is the last evidence we get that
            # the canvas is gone: make that terminal and drop queued timers.
            self._kill()
            return
        if callback is not None:
            callback()

    def dispose(self):
        """Remove the bar and cancel animation/completion callbacks.

        Use when discarding the bar, before destroying its canvas. hide()
        remains a temporary visual change and preserves completion callbacks.
        Safe to call after the canvas is already gone.
        """
        self._kill()
        self.hide()

    def _canvas_alive(self) -> bool:
        """False once the canvas has been destroyed (its activity was popped).

        Tk timers registered with ``after()`` outlive the widget they were
        scheduled from, so a progress update or an animation step can land on a
        canvas the activity stack already destroyed. tkinter then raises
        ``TclError('invalid command name ".!canvas2"')`` — in the Tk callback
        and, via scan.so's error path, in the scan worker thread, which takes
        the whole scan down with it.  Test doubles without ``winfo_exists`` are
        assumed alive.
        """
        if self._dead:
            return False
        checker = getattr(self._canvas, 'winfo_exists', None)
        if checker is None:
            return True
        try:
            return bool(checker())
        except Exception:
            return False

    def _kill(self):
        """Make the bar terminal: cancel pending timers, stop animating."""
        self._dead = True
        self._anim_id += 1
        for timer_id in list(self._after_ids):
            try:
                self._canvas.after_cancel(timer_id)
            except Exception:
                pass
        self._after_ids.clear()

    # -----------------------------------------------------------------
    # Internal rendering
    # -----------------------------------------------------------------

    def _redraw(self):
        """Update the progress bar, tolerating a canvas that is already gone.

        See ``_canvas_alive``: the canvas can disappear between two animation
        steps. Losing it must not raise — the bar simply goes terminal.
        """
        if not self._showing:
            return
        if not self._canvas_alive():
            self._kill()
            return
        try:
            self._render()
        except _TclError:
            self._kill()

    def _render(self):
        """Update the progress bar in-place (no flicker).

        First call creates canvas items; subsequent calls update coords/text
        via itemconfig/coords instead of delete/recreate.
        """
        if not self._showing:
            return

        # --- Background rect (create once) ---
        if not self._canvas.find_withtag(self._tag_bg):
            self._canvas.create_rectangle(
                self._x, self._y,
                self._x + self._width, self._y + self._height,
                fill=PROGRESS_BG,
                outline='',
                tags=self._tag_bg,
            )

        # --- Fill rect ---
        fill_width = int((self._progress / self._max) * self._width)
        fill_items = self._canvas.find_withtag(self._tag_fill)
        if fill_width > 0:
            if fill_items:
                self._canvas.coords(
                    fill_items[0],
                    self._x, self._y,
                    self._x + fill_width, self._y + self._height,
                )
            else:
                self._canvas.create_rectangle(
                    self._x, self._y,
                    self._x + fill_width, self._y + self._height,
                    fill=PROGRESS_FG,
                    outline='',
                    tags=self._tag_fill,
                )
        elif fill_items:
            self._canvas.delete(self._tag_fill)

        # --- Timer text (above message line) ---
        # Ground truth (read_tag_reading_2.png): "01'08''" above "ChkDIC...0/32keys"
        timer_items = self._canvas.find_withtag(self._tag_timer)
        if self._timer:
            if timer_items:
                self._canvas.itemconfig(timer_items[0], text=self._timer)
            else:
                self._canvas.create_text(
                    self._x + self._width // 2,
                    self._y - 18,
                    text=self._timer,
                    fill=PROGRESS_MSG_COLOR,
                    font=resources.get_font(10),
                    anchor=PROGRESS_MSG_ANCHOR,
                    tags=self._tag_timer,
                )
        elif timer_items:
            self._canvas.delete(self._tag_timer)

        # --- Message text (above bar) ---
        msg_items = self._canvas.find_withtag(self._tag_msg)
        if self._message:
            if msg_items:
                self._canvas.itemconfig(msg_items[0], text=self._message)
            else:
                self._canvas.create_text(
                    self._x + self._width // 2,
                    self._y - 2,
                    text=self._message,
                    fill=PROGRESS_MSG_COLOR,
                    font=resources.get_font(10),
                    anchor=PROGRESS_MSG_ANCHOR,
                    tags=self._tag_msg,
                )
        elif msg_items:
            self._canvas.delete(self._tag_msg)


# =====================================================================
# CheckedListView
# =====================================================================

class CheckedListView(ListView):
    """ListView with checkbox squares on the RIGHT side.

    Used for Backlight (radio), Volume (radio), Diagnosis (checklist).
    Unchecked: grey-outlined empty square on right side.
    Checked: blue-outlined square with inner blue-filled square on right side.
    Check state survives page changes.
    """

    def __init__(self, canvas, **kwargs):
        super().__init__(canvas, **kwargs)
        self._checked: set = set()  # Set of checked absolute indices
        self._tag_check = createTag(self, 'check')

    # -----------------------------------------------------------------
    # Check management
    # -----------------------------------------------------------------

    def check(self, idx: int, checked: bool = True):
        """Set check state for item at idx."""
        if checked:
            self._checked.add(idx)
        else:
            self._checked.discard(idx)
        if self._showing:
            self._redraw()

    def auto_show_chk(self):
        """Toggle check on current selection."""
        idx = self._selection
        if idx in self._checked:
            self._checked.discard(idx)
        else:
            self._checked.add(idx)
        if self._showing:
            self._redraw()

    def getCheckPosition(self) -> set:
        """Get set of checked indices."""
        return set(self._checked)

    # -----------------------------------------------------------------
    # Internal rendering (extends ListView)
    # -----------------------------------------------------------------

    def _delete_all(self):
        """Delete all canvas items including check marks."""
        super()._delete_all()
        self._canvas.delete(self._tag_check)

    def _draw_items(self):
        """Draw visible items with checkbox squares on the RIGHT side.

        Unchecked: grey-outlined empty square on right side.
        Checked: blue-outlined square with inner blue-filled square.
        Matches real device screenshots (backlight_1.png, volume_1.png).
        """
        if not self._items:
            return

        page_start = self._page * self._max_display
        page_end = min(page_start + self._max_display, len(self._items))
        font_spec = resources.get_font(self._text_size)

        half_box = CHECK_BOX_SIZE // 2

        for abs_idx in range(page_start, page_end):
            rel_idx = abs_idx - page_start
            y_pos = self._y + (rel_idx * self._item_height)
            is_selected = (abs_idx == self._selection)

            # --- Selection highlight rectangle ---
            if is_selected:
                self._canvas.create_rectangle(
                    0, y_pos,
                    SCREEN_W, y_pos + self._item_height,
                    fill=self._select_bg_color,
                    outline=SELECT_OUTLINE,
                    width=SELECT_OUTLINE_WIDTH,
                    tags=self._tag_bg,
                )
                text_color = SELECT_TEXT_COLOR
            else:
                text_color = self._title_color

            # --- Checkbox on RIGHT side ---
            chk_cx = SCREEN_W - CHECK_BOX_MARGIN_RIGHT - half_box
            chk_cy = y_pos + self._item_height // 2
            box_x0 = chk_cx - half_box
            box_y0 = chk_cy - half_box
            box_x1 = chk_cx + half_box
            box_y1 = chk_cy + half_box

            if abs_idx in self._checked:
                # Checked: outer blue border + inner blue fill
                self._canvas.create_rectangle(
                    box_x0, box_y0, box_x1, box_y1,
                    outline=CHECK_COLOR_CHECKED_BORDER,
                    fill='',
                    tags=self._tag_check,
                )
                self._canvas.create_rectangle(
                    box_x0 + CHECK_INNER_INSET, box_y0 + CHECK_INNER_INSET,
                    box_x1 - CHECK_INNER_INSET, box_y1 - CHECK_INNER_INSET,
                    fill=CHECK_COLOR_CHECKED_FILL,
                    outline='',
                    tags=self._tag_check,
                )
            else:
                # Unchecked: grey border, no fill
                self._canvas.create_rectangle(
                    box_x0, box_y0, box_x1, box_y1,
                    outline=CHECK_COLOR_UNCHECKED_BORDER,
                    fill='',
                    tags=self._tag_check,
                )

            # --- Icon ---
            has_icon = (abs_idx < len(self._icons) and
                        self._icons[abs_idx] is not None)
            icon_drawn = False

            if has_icon:
                icon_name = self._icons[abs_idx]
                color_key = 'selected' if is_selected else 'normal'
                img_key = (icon_name, color_key)
                photo = self._icon_images.get(img_key)
                if photo is not None:
                    icon_cy = y_pos + self._item_height // 2
                    self._canvas.create_image(
                        self._x + LIST_TEXT_X_NO_ICON, icon_cy,
                        image=photo,
                        anchor='center',
                        tags=self._tag_icon,
                    )
                    icon_drawn = True

            # --- Item text ---
            text_x = (LIST_TEXT_X_WITH_ICON if icon_drawn
                      else LIST_TEXT_X_NO_ICON)
            text_y = y_pos + self._item_height // 2

            self._canvas.create_text(
                text_x, text_y,
                text=self._items[abs_idx],
                fill=text_color,
                font=font_spec,
                anchor=LIST_TEXT_ANCHOR,
                tags=self._tag_text,
            )


# =====================================================================
# Toast
# =====================================================================

class Toast:
    """Toast overlay — matches original widget.so _showMask.

    The original uses create_image with an RGBA PhotoImage (tags_mask_layer)
    for the semi-transparent mask, then create_text for the message.
    PIL handles transparency + icon compositing. Tkinter handles text
    rendering with its native mononoki font (which works under QEMU).

    Layout (pixel-verified from pil_renderer._apply_toast):
        - 20% black dim on entire 240x240 screen
        - 205px-wide toast box at 50% black, vertically centered
        - PNG icon (23x23) at left margin inside box
        - White bold text centered in area right of icon
        - Margins: left=10, icon-text gap=5, right=5, top/bottom=10

    Icon mapping:
        'check'   -> res/img/right.png
        'error'   -> res/img/wrong.png
        'warning' -> res/img/wrong.png
        'info'    -> res/img/right.png
    """

    MASK_CENTER = TOAST_MASK_CENTER
    MASK_FULL = TOAST_MASK_FULL
    MASK_TOP_CENTER = TOAST_MASK_TOP_CENTER

    _ICON_FILES = {
        'check': 'right.png', 'error': 'wrong.png',
        'warning': 'wrong.png', 'info': 'right.png',
    }

    # Toast geometry constants (from pil_renderer)
    _TOAST_W = 220
    _ML = 10      # left margin
    _MG = 5       # gap from icon right edge to text
    _MR = 5       # right margin (from text to box right edge)
    _MTB = 10     # top/bottom margin
    _ICON_SZ = 23 # icon width/height

    def __init__(self, canvas, duration_ms=2000):
        self._canvas = canvas
        self._duration_ms = duration_ms
        self._showing = False
        self._timer_id = None
        self._raise_timer_id = None
        self._tag_mask = createTag(self, 'mask_layer')
        self._tag_text = createTag(self, 'msg')
        self._tk_mask = None  # prevent GC of PhotoImage

    def show(self, message, duration_ms=None, mode=None, icon=None, wrap='auto'):
        """Show toast overlay.

        Args:
            wrap: 'auto' — strip \\n, natural word-wrap, auto-reduce font >3 lines
                  'no-wrap' — preserve \\n exactly, no word wrapping
                  'no-resize' — natural word-wrap but never reduce font
        """
        self._clear()
        if duration_ms is None:
            duration_ms = self._duration_ms
        self._showing = True

        # Audio: short chime when a toast appears.  Local import to
        # avoid pulling pygame in for the hundreds of widgets that
        # never call show().
        try:
            import audio
            audio.playSystemToast()
        except Exception:
            pass

        self._draw(message, icon, wrap=wrap)

        # Re-raise toast elements to top of z-order — ensures toast
        # stays on top even if other widgets were drawn between show() calls
        try:
            self._canvas.tag_raise(self._tag_mask)
            self._canvas.tag_raise(self._tag_text)
        except Exception:
            pass

        # Defensive: some activities redraw widgets every keypress
        # (e.g. SimulationActivity's SimFields creates new canvas items
        # when focus moves or edit mode toggles).  Each new item lands at
        # the top of the z-order and covers the toast.  Re-raise on a
        # 50 ms poll while the toast is showing so the toast stays on top
        # regardless of what other widgets draw. Clearing/replacing the toast
        # cancels this timer so it cannot outlive the canvas or accumulate.
        def _reraise_loop():
            self._raise_timer_id = None
            if not self._showing:
                return
            try:
                self._canvas.tag_raise(self._tag_mask)
                self._canvas.tag_raise(self._tag_text)
            except Exception:
                pass
            try:
                self._raise_timer_id = self._canvas.after(50, _reraise_loop)
            except Exception:
                pass
        try:
            self._raise_timer_id = self._canvas.after(50, _reraise_loop)
        except Exception:
            pass

        if duration_ms and duration_ms > 0:
            self._timer_id = self._canvas.after(duration_ms, self.cancel)

    def _draw(self, message, icon, wrap='auto'):
        """Render mask layer (PIL RGBA) + text (tkinter canvas)."""
        from PIL import Image, ImageTk
        import os

        W, H = SCREEN_W, SCREEN_H
        tw = self._TOAST_W

        # --- Load icon ---
        icon_img = None
        if icon and icon in self._ICON_FILES:
            for d in [os.path.join(os.getcwd(), 'res', 'img'),
                      '/mnt/sdcard/root2/root/home/pi/ipk_app_main/res/img']:
                p = os.path.join(d, self._ICON_FILES[icon])
                if os.path.isfile(p):
                    icon_img = Image.open(p).convert('RGBA')
                    break

        icon_w = icon_img.width if icon_img else 0

        # --- Compute toast text lines ---
        import tkinter.font as tkfont
        font_size = 18
        tk_font = tkfont.Font(family='mononoki', size=font_size, weight='bold')
        lh = tk_font.metrics('linespace')
        ta_x = self._ML + icon_w + self._MG
        ta_w = tw - ta_x - self._MR

        if wrap == 'no-wrap':
            # Preserve \n exactly, no wrapping at all
            lines = [line.strip() for line in message.split('\n')]
        elif wrap == 'no-resize':
            # Natural wrap (strip \n), no font reduction
            clean = ' '.join(message.replace('\n', ' ').split())
            lines = self._wrap(clean, tk_font, ta_w)
        else:
            # 'auto': use \n as preferred break points (preserves semantic
            # phrases like "Wrong type found!"), then wrap any lines that
            # still overflow, then reduce font if >3 lines total.
            lines = []
            for paragraph in message.split('\n'):
                paragraph = paragraph.strip()
                if not paragraph:
                    continue
                if tk_font.measure(paragraph) <= ta_w:
                    lines.append(paragraph)
                else:
                    lines.extend(self._wrap(paragraph, tk_font, ta_w))
            # Auto-reduce font if more than 3 lines
            while len(lines) > 3 and font_size > 12:
                font_size -= 2
                tk_font = tkfont.Font(family='mononoki', size=font_size, weight='bold')
                lh = tk_font.metrics('linespace')
                lines = []
                for paragraph in message.split('\n'):
                    paragraph = paragraph.strip()
                    if not paragraph:
                        continue
                    if tk_font.measure(paragraph) <= ta_w:
                        lines.append(paragraph)
                    else:
                        lines.extend(self._wrap(paragraph, tk_font, ta_w))
        text_h = len(lines) * lh
        toast_h = max((self._ICON_SZ if icon_img else 20) + self._MTB * 2,
                      text_h + self._MTB * 2)

        # --- Center on screen ---
        tx = (W - tw) // 2
        ty = (H - toast_h) // 2

        # --- Build RGBA mask: dim + toast box + icon ---
        # Ground truth (user-observed on original device): when the action bar
        # is visible, the dim overlay does NOT cover the buttons so the
        # Rescan/Erase/etc label stays fully readable.
        # The legacy constant TAG_BTN_BG ('tags_btn_bg') was never drawn by
        # the current renderer (which uses 'button_bar' instead), so the
        # check below always missed and the mask covered the whole screen.
        # Match both tag names so this works no matter which renderer path
        # created the bar.
        from lib._constants import TAG_BTN_BG, BTN_BAR_Y0
        has_btn_bar = bool(self._canvas.find_withtag(TAG_BTN_BG)) or \
                      bool(self._canvas.find_withtag('button_bar'))
        dim_h = BTN_BAR_Y0 if has_btn_bar else H

        mask = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        dim = Image.new('RGBA', (W, dim_h), (0, 0, 0, 51))
        mask.paste(dim, (0, 0))
        # 50% black toast box
        box = Image.new('RGBA', (tw, toast_h), (0, 0, 0, 127))
        region = mask.crop((tx, ty, tx + tw, ty + toast_h))
        mask.paste(Image.alpha_composite(region, box), (tx, ty))
        # Icon
        if icon_img:
            ix = tx + self._ML
            iy = ty + (toast_h - icon_img.height) // 2
            mask.paste(icon_img, (ix, iy), icon_img)

        # --- Place mask on canvas ---
        self._tk_mask = ImageTk.PhotoImage(mask)
        self._canvas.create_image(
            0, 0, image=self._tk_mask, anchor='nw', tags=self._tag_mask)
        # Ensure mask renders above all other widgets (z-order fix)
        self._canvas.tag_raise(self._tag_mask)

        # --- Draw text using tkinter (native mononoki bold) ---
        text_cx = tx + ta_x + ta_w // 2
        text_y = ty + (toast_h - text_h) // 2 + lh // 2
        for line in lines:
            self._canvas.create_text(
                text_cx, text_y,
                text=line, fill='white',
                font=('mononoki', font_size, 'bold'), anchor='center',
                tags=self._tag_text)
            text_y += lh
        # Ensure text renders above the mask layer (z-order fix)
        self._canvas.tag_raise(self._tag_text)

    @staticmethod
    def _wrap(text, font, max_w):
        """Word-wrap text to fit within max_w pixels.

        Respects explicit \\n line breaks first, then wraps long lines.
        """
        result = []
        for paragraph in text.split('\n'):
            words = paragraph.split()
            if not words:
                result.append('')
                continue
            cur = ''
            for word in words:
                test = (cur + ' ' + word).strip()
                if font.measure(test) <= max_w:
                    cur = test
                else:
                    if cur:
                        result.append(cur)
                    cur = word
            if cur:
                result.append(cur)
        return result or [text]

    def cancel(self):
        """Hide toast and cancel its auto-dismiss and overlay-raise timers."""
        if self._timer_id is not None:
            self._canvas.after_cancel(self._timer_id)
            self._timer_id = None
        self._clear()
        self._showing = False

    def isShow(self):
        return self._showing

    def _clear(self):
        if self._raise_timer_id is not None:
            self._canvas.after_cancel(self._raise_timer_id)
            self._raise_timer_id = None
        if self._timer_id is not None:
            self._canvas.after_cancel(self._timer_id)
            self._timer_id = None
        self._canvas.delete(self._tag_mask)
        self._canvas.delete(self._tag_text)
        self._tk_mask = None


# =====================================================================
# BatteryBar
# =====================================================================

class BatteryBar:
    """Battery level indicator in title bar.

    Position: (208, 15) -- top-right of title bar.

    Rendering (from ``_constants.py`` / ``UI_SPEC.md``):

    - External rect: ``(BATTERY_X, BATTERY_Y)`` to
      ``(BATTERY_X+BATTERY_W, BATTERY_Y+BATTERY_H)`` = (208,15)->(230,27),
      outline=white, width=2, no fill.
    - Contact pip: small rect at (230, 19.2) to (232.4, 22.8), fill=white.
    - Internal fill: starts at x=210, width proportional to percent.
      Color: green if > 50, yellow if 20-50, red if < 20.
    - Charging indicator: lightning bolt symbol overlaid when charging.

    Tags: ``{uid}:bat_outline``, ``{uid}:bat_pip``,
    ``{uid}:bat_fill``, ``{uid}:bat_charge``
    """

    def __init__(self, canvas, x=BATTERY_X, y=BATTERY_Y):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: X coordinate of battery body top-left (default 208).
            y: Y coordinate of battery body top-left (default 15).
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._percent = 100
        self._charging = False
        self._showing = False
        self._destroyed = False

        # Canvas tags -- unique per instance
        self._tag_outline = createTag(self, 'bat_outline')
        self._tag_pip = createTag(self, 'bat_pip')
        self._tag_fill = createTag(self, 'bat_fill')
        self._tag_charge = createTag(self, 'bat_charge')

    def setBattery(self, percent):
        """Set battery level 0-100.  Updates fill width and color.

        Args:
            percent: integer 0-100, or None for an unknown reading.
        """
        self._percent = None if percent is None else max(0, min(100, int(percent)))
        if self._showing:
            self._draw()

    def setCharging(self, charging):
        """Show/hide charging indicator.

        Args:
            charging: bool -- True to show lightning bolt.
        """
        self._charging = bool(charging)
        if self._showing:
            self._draw()

    def show(self):
        """Draw battery bar on canvas."""
        if self._destroyed:
            return
        self._showing = True
        self._draw()

    def hide(self):
        """Remove battery bar from canvas."""
        self._showing = False
        self._delete_all()

    def destroy(self):
        """Mark as destroyed (won't draw)."""
        self._destroyed = True
        self._showing = False
        self._delete_all()

    def isDestroy(self):
        """Check if destroyed.

        Returns:
            bool: True if destroy() has been called.
        """
        return self._destroyed

    def isShowing(self):
        """Check if currently displayed.

        Returns:
            bool: True if battery bar is visible on canvas.
        """
        return self._showing

    def _delete_all(self):
        """Remove all battery canvas items."""
        self._canvas.delete(self._tag_outline)
        self._canvas.delete(self._tag_pip)
        self._canvas.delete(self._tag_fill)
        self._canvas.delete(self._tag_charge)

    def _get_fill_color(self):
        """Return the fill color based on current percent and charging state.

        Returns:
            str: hex color string.
        """
        if self._charging:
            return BATTERY_COLOR_CHARGING
        if self._percent > BATTERY_THRESHOLD_HIGH:
            return BATTERY_COLOR_HIGH
        if self._percent >= BATTERY_THRESHOLD_LOW:
            return BATTERY_COLOR_MED
        return BATTERY_COLOR_LOW

    def _draw(self):
        """Redraw the full battery bar."""
        self._delete_all()
        if not self._showing:
            return

        # --- External body outline ---
        self._canvas.create_rectangle(
            self._x, self._y,
            self._x + BATTERY_W, self._y + BATTERY_H,
            outline=BATTERY_OUTLINE_COLOR,
            width=BATTERY_OUTLINE_WIDTH,
            fill='',
            tags=self._tag_outline,
        )

        # --- Contact pip (positive terminal nub) ---
        self._canvas.create_rectangle(
            BATTERY_PIP_X0, BATTERY_PIP_Y0,
            BATTERY_PIP_X1, BATTERY_PIP_Y1,
            fill=BATTERY_PIP_COLOR,
            outline=BATTERY_PIP_COLOR,
            width=BATTERY_PIP_WIDTH,
            tags=self._tag_pip,
        )

        if self._percent is None:
            self._canvas.create_text(
                self._x + BATTERY_W // 2, self._y + BATTERY_H // 2,
                text='?', fill='#FFFFFF', font=('mononoki', 7),
                anchor='center', tags=self._tag_fill,
            )
            return

        # --- Internal fill ---
        fill_w = int(BATTERY_FILL_MAX_W * self._percent / 100)
        if fill_w > 0:
            color = self._get_fill_color()
            self._canvas.create_rectangle(
                BATTERY_FILL_X0, BATTERY_FILL_Y0,
                BATTERY_FILL_X0 + fill_w, BATTERY_FILL_Y1,
                fill=color,
                outline='',
                width=0,
                tags=self._tag_fill,
            )

        # --- Charging indicator ---
        if self._charging:
            cx = self._x + BATTERY_W // 2
            cy = self._y + BATTERY_H // 2
            self._canvas.create_text(
                cx, cy,
                text='\u26A1',  # HIGH VOLTAGE SIGN (lightning bolt)
                fill='#FFFFFF',
                font=('mononoki', 7),
                anchor='center',
                tags=self._tag_charge,
            )


# =====================================================================
# PageIndicator
# =====================================================================

class PageIndicator:
    """Scroll arrows showing pagination position.

    Shows a small up-pointing triangle at the top of the content area
    when the current page is not the first page, and a small
    down-pointing triangle at the bottom when it is not the last page.

    Used by ListView internally but also available as a standalone
    widget for custom scrollable views.
    """

    def __init__(self, canvas, x=0, y=CONTENT_Y0, width=SCREEN_W, height=CONTENT_H):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge x-coordinate.
            y: Top edge y-coordinate (default: content area top).
            width: Width of the indicator area.
            height: Height of the indicator area.
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._width = width
        self._height = height

        # State
        self._top_enable = False
        self._bottom_enable = False
        self._top_value = 0
        self._top_max = 0
        self._bottom_total = 0
        self._bottom_current = 0
        self._loop = False
        self._showing = False

        # Canvas tags
        self._tag_arrow_up = createTag(self, 'arrow_up')
        self._tag_arrow_down = createTag(self, 'arrow_down')

    # -----------------------------------------------------------------
    # Configuration
    # -----------------------------------------------------------------

    def setTopIndicatorEnable(self, enable: bool):
        """Show/hide the up arrow."""
        self._top_enable = enable
        if self._showing:
            self.update()

    def setBottomIndicatorEnable(self, enable: bool):
        """Show/hide the down arrow."""
        self._bottom_enable = enable
        if self._showing:
            self.update()

    def setTopIndicatorValue(self, value: int):
        """Set the current position for the top indicator."""
        self._top_value = value
        if self._showing:
            self.update()

    def setTopIndicatorMax(self, max_val: int):
        """Set the maximum position for the top indicator."""
        self._top_max = max_val
        if self._showing:
            self.update()

    def setLoop(self, loop: bool):
        """Enable or disable wrap-around mode."""
        self._loop = loop

    def setupBottomIndicator(self, total: int, current: int):
        """Set total item count and current position for the bottom indicator."""
        self._bottom_total = total
        self._bottom_current = current
        if self._showing:
            self.update()

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Display the indicators on the canvas."""
        self._showing = True
        self.update()

    def hide(self):
        """Remove indicators from canvas."""
        self._showing = False
        self._canvas.delete(self._tag_arrow_up)
        self._canvas.delete(self._tag_arrow_down)

    def showing(self) -> bool:
        """Check if the indicator is currently visible."""
        return self._showing

    # -----------------------------------------------------------------
    # Rendering
    # -----------------------------------------------------------------

    def update(self):
        """Redraw the indicators based on current state."""
        self._canvas.delete(self._tag_arrow_up)
        self._canvas.delete(self._tag_arrow_down)

        if not self._showing:
            return

        mid_x = self._x + self._width // 2

        # Up arrow at top-center of content area
        if self._top_enable:
            self._canvas.create_text(
                mid_x, self._y + 2,
                text='\u25b2',  # BLACK UP-POINTING TRIANGLE
                fill=PAGE_INDICATOR_COLOR,
                font=resources.get_font(8),
                anchor='n',
                tags=self._tag_arrow_up,
            )

        # Down arrow at bottom-center of content area
        if self._bottom_enable:
            self._canvas.create_text(
                mid_x, self._y + self._height - 2,
                text='\u25bc',  # BLACK DOWN-POINTING TRIANGLE
                fill=PAGE_INDICATOR_COLOR,
                font=resources.get_font(8),
                anchor='s',
                tags=self._tag_arrow_down,
            )


# =====================================================================
# ConsoleView
# =====================================================================

class ConsoleView:
    """Monospace scrolling text display for PM3 output.

    Used by ConsolePrinterActivity for real-time PM3 command output,
    LUA script output, and Read key recovery progress.

    Ground truth: lua_console_*.png — full-screen black background,
    white monospace text, no title/button bar.

    Key handling (from read_console_common.sh lines 27-35):
        UP/M2:    textfontsizeup (zoom in, max 14)
        DOWN/M1:  textfontsizedown (zoom out, min 6)
        RIGHT:    horizontal scroll right
        LEFT:     horizontal scroll left

    Default font size: 14 (max). Range: 6-14.
    """

    _FONT_SIZE_MIN = 6
    _FONT_SIZE_MAX = 14
    _FONT_SIZE_DEFAULT = 14
    _H_SCROLL_STEP = 20  # pixels per horizontal scroll step

    def __init__(self, canvas, x=0, y=0, width=SCREEN_W, height=SCREEN_H):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge x-coordinate.
            y: Top edge y-coordinate (0 for full-screen console).
            width: Width of the console area.
            height: Height of the console area.
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._width = width
        self._height = height

        # Text storage
        self._lines = []

        # Font size (zoom level)
        self._font_size = self._FONT_SIZE_DEFAULT
        self._line_height = self._font_size + 2  # approximate

        # Scroll state
        self._scroll_offset = 0  # first visible line index (vertical)
        self._h_offset = 0       # horizontal scroll offset in pixels
        self._max_visible = self._height // self._line_height

        # Visibility
        self._showing = False

        # Canvas tags
        self._tag_line = createTag(self, 'console_line')
        self._tag_bg = createTag(self, 'console_bg')
        self._tag_scrollbar = createTag(self, 'console_scrollbar')

    # -----------------------------------------------------------------
    # Text manipulation
    # -----------------------------------------------------------------

    def addLine(self, text: str):
        """Add a single line of text. Auto-scroll if at bottom."""
        at_bottom = self._is_at_bottom()
        self._lines.append(text)
        if at_bottom:
            self.scrollToBottom()
        if self._showing:
            self._redraw()

    def addText(self, text: str):
        """Add text that may contain newlines. Split into individual lines."""
        parts = text.split('\n')
        at_bottom = self._is_at_bottom()
        self._lines.extend(parts)
        if at_bottom:
            self.scrollToBottom()
        if self._showing:
            self._redraw()

    def clear(self):
        """Remove all stored text and clear the canvas."""
        self._lines.clear()
        self._scroll_offset = 0
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Scrolling
    # -----------------------------------------------------------------

    def scrollUp(self):
        """Scroll up one line (if possible)."""
        if self._scroll_offset > 0:
            self._scroll_offset -= 1
            if self._showing:
                self._redraw()

    def scrollDown(self):
        """Scroll down one line (if possible)."""
        max_offset = max(0, len(self._lines) - self._max_visible)
        if self._scroll_offset < max_offset:
            self._scroll_offset += 1
            if self._showing:
                self._redraw()

    def scrollToBottom(self):
        """Jump scroll offset to show the last lines."""
        self._scroll_offset = max(0, len(self._lines) - self._max_visible)

    def _is_at_bottom(self):
        """Check if currently scrolled to bottom."""
        max_offset = max(0, len(self._lines) - self._max_visible)
        return self._scroll_offset >= max_offset

    # -----------------------------------------------------------------
    # Zoom (font size control)
    # Ground truth: read_console_common.sh — UP/M2=zoom in, DOWN/M1=zoom out
    # -----------------------------------------------------------------

    def textfontsizeup(self):
        """Increase font size (zoom in). Max 14.

        Binary symbol: activity_main_strings.txt textfontsizeup
        """
        if self._font_size < self._FONT_SIZE_MAX:
            self._font_size += 1
            self._update_metrics()
            if self._showing:
                self._redraw()

    def textfontsizedown(self):
        """Decrease font size (zoom out). Min 6.

        Binary symbol: activity_main_strings.txt textfontsizedown
        """
        if self._font_size > self._FONT_SIZE_MIN:
            self._font_size -= 1
            self._update_metrics()
            if self._showing:
                self._redraw()

    def _update_metrics(self):
        """Recalculate line height and visible lines after font change."""
        self._line_height = self._font_size + 2
        self._max_visible = self._height // self._line_height
        # Clamp scroll offset
        max_offset = max(0, len(self._lines) - self._max_visible)
        if self._scroll_offset > max_offset:
            self._scroll_offset = max_offset

    def autofit_font_size(self):
        """Calculate font size so the longest line fits within screen width.

        Tries font sizes 14 down to 6, picks largest where longest line
        fits within self._width. Uses tkinter font metrics.
        """
        if not self._lines:
            return
        longest = max(self._lines, key=len)
        if not longest:
            return
        try:
            import tkinter.font as tkfont
            for size in range(self._FONT_SIZE_MAX, self._FONT_SIZE_MIN - 1, -1):
                f = tkfont.Font(family='mononoki', size=size)
                if f.measure(longest) <= self._width - 8:  # 4px padding each side
                    self._font_size = size
                    self._update_metrics()
                    return
            # Even min size doesn't fit — use min
            self._font_size = self._FONT_SIZE_MIN
            self._update_metrics()
        except Exception:
            pass  # tkinter.font not available (test env)

    def _get_max_h_offset(self):
        """Max horizontal offset: longest line width minus visible width."""
        if not self._lines:
            return 0
        longest = max(self._lines, key=len)
        try:
            import tkinter.font as tkfont
            font = tkfont.Font(font=resources.get_font(self._font_size))
            content_w = font.measure(longest)
        except Exception:
            content_w = len(longest) * self._font_size
        return max(0, int(content_w - self._width + 8))

    # -----------------------------------------------------------------
    # Horizontal scroll
    # Ground truth: read_console_common.sh — RIGHT/LEFT = hscroll
    # -----------------------------------------------------------------

    def scrollRight(self):
        """Scroll right (shift text left to reveal overflow).

        Clamps to content extent — cannot scroll beyond the longest line.
        """
        max_h = self._get_max_h_offset()
        if self._h_offset < max_h:
            self._h_offset = min(self._h_offset + self._H_SCROLL_STEP, max_h)
            if self._showing:
                self._redraw()

    def scrollLeft(self):
        """Scroll left (shift text right, min 0)."""
        if self._h_offset > 0:
            self._h_offset = max(0, self._h_offset - self._H_SCROLL_STEP)
            if self._showing:
                self._redraw()

    # -----------------------------------------------------------------
    # Query
    # -----------------------------------------------------------------

    def getLineCount(self):
        """Return total number of stored lines."""
        return len(self._lines)

    @property
    def font_size(self):
        """Current font size (for testing)."""
        return self._font_size

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Render background + all visible lines to the canvas."""
        self._showing = True
        self._redraw()

    def hide(self):
        """Remove all console items from the canvas."""
        self._showing = False
        self._canvas.delete(self._tag_line)
        self._canvas.delete(self._tag_bg)
        self._canvas.delete(self._tag_scrollbar)

    # -----------------------------------------------------------------
    # Internal rendering
    # -----------------------------------------------------------------

    def _redraw(self):
        """Clear and redraw background + visible lines.

        Ground truth: lua_console_*.png — black background, white monospace.
        """
        self._canvas.delete(self._tag_line)
        self._canvas.delete(self._tag_bg)
        if not self._showing:
            return

        # Black background (ground truth: lua_console screenshots — pure black #000000)
        self._canvas.create_rectangle(
            self._x, self._y,
            self._x + self._width, self._y + self._height,
            fill='#000000', outline='',
            tags=self._tag_bg,
        )

        end = min(self._scroll_offset + self._max_visible, len(self._lines))
        font_spec = resources.get_font(self._font_size)

        for i, line_idx in enumerate(range(self._scroll_offset, end)):
            y_pos = self._y + i * self._line_height
            self._canvas.create_text(
                self._x + 4 - self._h_offset, y_pos,
                text=self._lines[line_idx],
                fill=CONSOLE_TEXT_COLOR,
                font=font_spec,
                anchor='nw',
                tags=self._tag_line,
            )

        # Scrollbar (4px wide, right edge)
        self._canvas.delete(self._tag_scrollbar)
        total = len(self._lines)
        if total > self._max_visible:
            sb_w = 4
            sb_x = self._x + self._width - sb_w
            sb_h = self._height
            # Track
            self._canvas.create_rectangle(
                sb_x, self._y, sb_x + sb_w, self._y + sb_h,
                fill='#444444', outline='', tags=self._tag_scrollbar)
            # Thumb
            thumb_h = max(8, int(sb_h * self._max_visible / total))
            thumb_y = self._y + int(sb_h * self._scroll_offset / total)
            self._canvas.create_rectangle(
                sb_x, thumb_y, sb_x + sb_w, thumb_y + thumb_h,
                fill='#AAAAAA', outline='', tags=self._tag_scrollbar)


# =====================================================================
# InputMethods
# =====================================================================

class InputMethods:
    """Hex/text per-character input editor.

    Used for manual MIFARE key entry (KeyEnterM1Activity) and
    Simulation UID entry.  Shows a row of character boxes with one
    focused/highlighted character that can be changed via roll-up/down.

    Parameters from SPEC:
        bakcolor='#ffffff', datacolor='#000000', highlightcolor='#cccccc'
    """

    # Hex character set for roll selection
    _HEX_CHARS = '0123456789ABCDEF'
    _DEC_CHARS = '0123456789'
    # Text mode cycles through these sets (M2 / input:charset)
    _TEXT_CHARSETS = (
        'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
        'abcdefghijklmnopqrstuvwxyz',
        '0123456789',
        ' .,-_/:@#!?+*()&=<>%',
    )
    _CHARSET_NAMES = ('ABC', 'abc', '123', '!@#')

    def __init__(self, canvas, x=0, y=CONTENT_Y0, h=CONTENT_H,
                 format='hex', length=12, placeholder='FFFFFFFFFFFF'):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge x-coordinate.
            y: Top edge y-coordinate.
            h: Height of the input area.
            format: Input format -- ``'hex'`` for hexadecimal characters,
                    ``'text'`` for general text.
            length: Number of characters in the input field.
            placeholder: Default value to display.
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._h = h
        self._format = format
        self._length = length

        # Character state
        self._chars = list(
            placeholder[:length].ljust(length, '0' if format == 'hex' else ' ')
        )
        self._focus = 0
        self._scroll = 0  # first visible text line (text mode only)

        # Character sets the roll keys cycle through
        if format == 'hex':
            self._charsets = (self._HEX_CHARS,)
        elif format == 'dec':
            self._charsets = (self._DEC_CHARS,)
        else:
            self._charsets = self._TEXT_CHARSETS
        self._charset = 0

        # Appearance
        self._bg_color = INPUT_BG_COLOR
        self._data_color = INPUT_DATA_COLOR
        self._highlight_color = INPUT_HIGHLIGHT_COLOR

        # Box dimensions
        self._box_w = 18 if format == 'hex' else 14
        # Center the row of boxes horizontally
        total_w = self._box_w * self._length
        self._box_x0 = self._x + (SCREEN_W - total_w) // 2
        self._box_y0 = self._y + (self._h - 24) // 2  # center vertically, box h ~24

        # Visibility
        self._showing = False

        # Canvas tags
        self._tag_box = createTag(self, 'input_box')
        self._tag_char = createTag(self, 'input_char')
        self._tag_cursor = createTag(self, 'input_cursor')

    # -----------------------------------------------------------------
    # Value management
    # -----------------------------------------------------------------

    def setValue(self, value: str):
        """Set the current value. Truncates or pads to length."""
        if self._format == 'hex':
            padded = value.upper()[:self._length].ljust(self._length, '0')
        else:
            padded = value[:self._length].ljust(self._length, ' ')
        self._chars = list(padded)
        if self._showing:
            self._redraw()

    def getValue(self) -> str:
        """Get the current value as a string."""
        return ''.join(self._chars)

    # -----------------------------------------------------------------
    # Focus / navigation
    # -----------------------------------------------------------------

    def setFocus(self, idx: int):
        """Set which character index is focused."""
        self._focus = max(0, min(idx, self._length - 1))
        if self._showing:
            self._redraw()

    def getFocus(self) -> int:
        """Get the currently focused character index."""
        return self._focus

    def nextChar(self):
        """Move focus one position to the right (wraps)."""
        self._focus = (self._focus + 1) % self._length
        if self._showing:
            self._redraw()

    def prevChar(self):
        """Move focus one position to the left (wraps)."""
        self._focus = (self._focus - 1) % self._length
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Character roll
    # -----------------------------------------------------------------

    def _current_charset(self) -> str:
        return self._charsets[self._charset]

    def setCharset(self, index: int):
        """Select the active character set by index (clamped)."""
        self._charset = max(0, min(index, len(self._charsets) - 1))
        self._coerce_focus_char()
        if self._showing:
            self._redraw()

    def nextCharset(self) -> bool:
        """Cycle to the next character set.

        Returns True when the set changed (text mode), False for hex/dec.
        """
        if len(self._charsets) <= 1:
            return False
        self._charset = (self._charset + 1) % len(self._charsets)
        self._coerce_focus_char()
        if self._showing:
            self._redraw()
        return True

    def getCharsetName(self) -> str:
        """Short name of the active set ('ABC', 'abc', '123', 'sym')."""
        if self._format == 'hex':
            return 'HEX'
        if self._charset < len(self._CHARSET_NAMES):
            return self._CHARSET_NAMES[self._charset]
        return ''

    def _coerce_focus_char(self):
        """When the set changes, show a member of it at the cursor."""
        chars = self._current_charset()
        if self._chars[self._focus] not in chars:
            self._chars[self._focus] = chars[0]

    def delete(self):
        """Clear the focused character in place (no cursor move)."""
        self._chars[self._focus] = '0' if self._format == 'hex' else ' '
        if self._showing:
            self._redraw()

    def rollUp(self):
        """Step the focused character up within the active set (wraps)."""
        chars = self._current_charset()
        idx = chars.find(self._chars[self._focus])
        idx = 0 if idx < 0 else (idx + 1) % len(chars)
        self._chars[self._focus] = chars[idx]
        if self._showing:
            self._redraw()

    def rollDown(self):
        """Step the focused character down within the active set (wraps)."""
        chars = self._current_charset()
        idx = chars.find(self._chars[self._focus])
        idx = 0 if idx < 0 else (idx - 1) % len(chars)
        self._chars[self._focus] = chars[idx]
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Query
    # -----------------------------------------------------------------

    def isComplete(self) -> bool:
        """Check if all characters are filled (non-placeholder).

        For hex: all characters must be valid hex digits.
        For text: all characters must be non-space.
        """
        if self._format == 'hex':
            return all(c.upper() in self._HEX_CHARS for c in self._chars)
        return all(c != ' ' for c in self._chars)

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Render input boxes on the canvas."""
        self._showing = True
        self._redraw()

    def hide(self):
        """Remove all input items from canvas."""
        self._showing = False
        self._canvas.delete(self._tag_box)
        self._canvas.delete(self._tag_char)
        self._canvas.delete(self._tag_cursor)

    # -----------------------------------------------------------------
    # Internal rendering
    # -----------------------------------------------------------------

    def _redraw(self):
        """Clear and redraw the input widget."""
        self._canvas.delete(self._tag_box)
        self._canvas.delete(self._tag_char)
        self._canvas.delete(self._tag_cursor)

        if not self._showing:
            return

        if self._format == 'text':
            self._redraw_text()
        else:
            self._redraw_boxes()

    def _redraw_boxes(self):
        """Hex/dec mode: a row of per-character boxes (unchanged)."""
        font_spec = resources.get_font(12)

        for i in range(self._length):
            bx = self._box_x0 + i * self._box_w
            by = self._box_y0
            bx2 = bx + self._box_w
            by2 = by + 24

            # Box background -- highlighted if focused
            is_focused = (i == self._focus)
            bg = self._highlight_color if is_focused else self._bg_color

            self._canvas.create_rectangle(
                bx, by, bx2, by2,
                fill=bg,
                outline='#999999',
                width=1,
                tags=self._tag_box,
            )

            # Character text
            cx = bx + self._box_w // 2
            cy = by + 12  # vertical center of 24px box
            self._canvas.create_text(
                cx, cy,
                text=self._chars[i],
                fill=self._data_color,
                font=font_spec,
                anchor='center',
                tags=self._tag_char,
            )

    # Text mode: a command-line-like editor.  The value is a plain string,
    # soft-wrapped to the screen at word boundaries (spaces); a word longer
    # than a line is hard-broken.  A reverse-video cursor marks the focused
    # character, and the view scrolls only if the text needs more rows than
    # fit (dormant for short notes).
    _TEXT_FONT_SIZE = 14
    _TEXT_GUTTER = 15
    _TEXT_LINE_PAD = 3         # extra leading between text rows
    _TEXT_CHAR_W_FALLBACK = 8  # used when the canvas can't measure the font
    _TEXT_TEXT_H_FALLBACK = 18

    def _text_metrics(self, font_spec):
        """``(char_width, text_height)`` for the font, measured if possible.

        The sample has an ascender and a descender so the height is the
        full line box, which the cursor block matches.
        """
        sample = 'Mg' * 10
        try:
            tid = self._canvas.create_text(
                -1000, -1000, text=sample, font=font_spec, anchor='nw')
            bbox = self._canvas.bbox(tid)
            self._canvas.delete(tid)
            if bbox:
                width = bbox[2] - bbox[0]
                height = bbox[3] - bbox[1]
                char_w = (max(1, int(round(width / len(sample))))
                          if width > 0 else self._TEXT_CHAR_W_FALLBACK)
                text_h = height if height > 0 else self._TEXT_TEXT_H_FALLBACK
                return char_w, text_h
        except Exception:
            pass
        return self._TEXT_CHAR_W_FALLBACK, self._TEXT_TEXT_H_FALLBACK

    @staticmethod
    def _cell_width(ch):
        """Display columns a character occupies (full-width CJK = 2)."""
        return 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1

    def _line_width(self, start, end):
        """Display width, in columns, of ``_chars[start:end]``."""
        return sum(self._cell_width(c) for c in self._chars[start:end])

    def _wrap_lines(self, cols):
        """Greedy wrap into ``(start, end)`` ranges by display width.

        A line holds up to *cols* display columns; it breaks at the last
        space when one fits (Latin words stay whole), otherwise hard-breaks
        (a run of CJK, or a word longer than the line).  A break space is
        consumed (not shown).
        """
        text = self._chars
        n = len(text)
        lines = []
        start = 0
        while start < n:
            width = 0
            end = start
            while end < n and width + self._cell_width(text[end]) <= cols:
                width += self._cell_width(text[end])
                end += 1
            if end >= n:
                lines.append((start, n))
                break
            brk = -1
            for i in range(end - 1, start - 1, -1):
                if text[i] == ' ':
                    brk = i
                    break
            if brk > start:
                lines.append((start, brk))
                start = brk + 1
            else:
                if end == start:        # a single column wider than the line
                    end = start + 1
                lines.append((start, end))
                start = end
        return lines or [(0, n)]

    def _cursor_cell(self, lines, idx):
        """``(row, col)`` (col in display columns) of the focused index."""
        for r, (s, e) in enumerate(lines):
            if s <= idx < e:
                return r, self._line_width(s, idx)
            if idx == e:
                nxt = lines[r + 1][0] if r + 1 < len(lines) else None
                if nxt != e:            # a space was consumed at the break
                    return r, self._line_width(s, e)
        s, e = lines[-1]
        return len(lines) - 1, min(self._line_width(s, idx),
                                   self._line_width(s, e))

    def _redraw_text(self):
        font_spec = resources.get_font(self._TEXT_FONT_SIZE)
        char_w, text_h = self._text_metrics(font_spec)
        line_h = text_h + self._TEXT_LINE_PAD
        usable = SCREEN_W - 2 * self._TEXT_GUTTER
        cols = max(1, usable // char_w)
        x0 = max(self._TEXT_GUTTER, (SCREEN_W - cols * char_w) // 2)
        y0 = self._y + 8
        bottom = self._y + self._h - 6
        visible = max(1, (bottom - y0) // line_h)

        lines = self._wrap_lines(cols)
        row, col = self._cursor_cell(lines, self._focus)

        # Keep the cursor line on screen (dormant for a short note).
        offset = max(0, min(self._scroll, max(0, len(lines) - visible)))
        if row < offset:
            offset = row
        elif row >= offset + visible:
            offset = row - visible + 1
        self._scroll = offset

        for i in range(visible):
            li = offset + i
            if li >= len(lines):
                break
            s, e = lines[li]
            self._canvas.create_text(
                x0, y0 + i * line_h, text=''.join(self._chars[s:e]),
                fill=self._data_color, font=font_spec, anchor='nw',
                tags=self._tag_char)

        # Reverse-video cursor: a block the size of the glyph box, with the
        # character redrawn white on top and the same anchor as the text row
        # so it lines up exactly.
        cx = x0 + col * char_w
        cy = y0 + (row - offset) * line_h
        cw = self._cell_width(self._chars[self._focus]) * char_w
        self._canvas.create_rectangle(
            cx, cy, cx + cw, cy + text_h,
            fill='#000000', outline='', tags=self._tag_cursor)
        self._canvas.create_text(
            cx, cy, text=self._chars[self._focus], fill='#FFFFFF',
            font=font_spec, anchor='nw', tags=self._tag_cursor)


# =====================================================================
# KeyboardInput — on-screen character keyboard (e.g. renaming dumps)
# =====================================================================

class KeyboardInput:
    """On-screen keyboard with a text preview box above a key grid.

    The character rows come from the active language pack's "_keyboard"
    list (resources.get_keyboard_layout()), falling back to the built-in
    English rows, so new languages can supply their own layout without code
    changes. A DEL key is always appended by the widget.

    The preview shows *placeholder* in grey until the first character is
    typed; deleting every typed character shows the placeholder again.

    Keys: moveLeft/moveRight/moveUp/moveDown move the highlight (wrapping),
    press() types the highlighted character or deletes on DEL.
    """

    DEL = '\x7f'                 # key id for the delete key
    PLACEHOLDER_COLOR = '#999999'
    KEY_OUTLINE = '#999999'
    MAX_CELL_W = 28
    MAX_CELL_H = 26
    MIN_CELL_H = 20
    PREVIEW_H = 24
    GAP = 6

    def __init__(self, canvas, x=0, y=CONTENT_Y0, h=CONTENT_H,
                 rows=None, placeholder='', max_len=40):
        """
        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge x-coordinate.
            y: Top edge y-coordinate.
            h: Height of the keyboard area (preview + grid).
            rows: Sequence of strings, one per key row. None = language pack.
            placeholder: Grey text shown while nothing has been typed.
            max_len: Maximum number of characters that can be typed.
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._h = h
        self._placeholder = placeholder or ''
        self._max_len = max_len
        self._text = ''

        if rows is None:
            getter = getattr(resources, 'get_keyboard_layout', None)
            rows = getter() if getter else None
        if not rows:
            rows = ('ABCDEFGH', 'IJKLMNOP', 'QRSTUVWX', 'YZ012345', '6789-_')
        self._rows = self._buildRows(rows)

        # Grid geometry: widest row sets the column count; DEL spans the
        # remaining columns of its row.
        self._cols = max(sum(span for _k, span in r) for r in self._rows)
        self._cell_w = min(self.MAX_CELL_W, (SCREEN_W - 12) // self._cols)
        grid_top = self.PREVIEW_H + 2 * self.GAP
        avail_h = self._h - grid_top - 2
        self._cell_h = min(self.MAX_CELL_H, avail_h // len(self._rows))
        if self._cell_h < self.MIN_CELL_H:
            self._cell_h = self.MIN_CELL_H
        # Rows that fit on screen; the grid scrolls when there are more
        self._visible_rows = max(1, min(len(self._rows), avail_h // self._cell_h))
        self._first_row = 0
        self._grid_x0 = self._x + (SCREEN_W - self._cell_w * self._cols) // 2
        self._grid_y0 = self._y + grid_top

        self._focus_row = 0
        self._focus_idx = 0

        self._showing = False
        self._tag_preview = createTag(self, 'kb_preview')
        self._tag_key = createTag(self, 'kb_key')
        self._tag_label = createTag(self, 'kb_label')

    # -----------------------------------------------------------------
    # Layout helpers
    # -----------------------------------------------------------------

    def _buildRows(self, rows):
        """Rows as lists of (key, span); DEL appended after the last row."""
        built = [[(ch, 1) for ch in row] for row in rows if row]
        cols = max(len(r) for r in built)
        last = built[-1]
        if len(last) < cols:
            last.append((self.DEL, cols - len(last)))
        else:
            built.append([(self.DEL, min(2, cols))])
        return built

    def _startCol(self, row, idx):
        """Grid column where key *idx* of *row* starts."""
        return sum(span for _k, span in self._rows[row][:idx])

    def _idxAtCol(self, row, col):
        """Index of the key covering grid column *col* in *row*."""
        pos = 0
        for i, (_k, span) in enumerate(self._rows[row]):
            if col < pos + span:
                return i
            pos += span
        return len(self._rows[row]) - 1

    # -----------------------------------------------------------------
    # Text
    # -----------------------------------------------------------------

    def getText(self) -> str:
        """Characters typed so far ('' while the placeholder is shown)."""
        return self._text

    def setText(self, text: str):
        """Replace the typed text (truncated to max_len)."""
        self._text = (text or '')[:self._max_len]
        if self._showing:
            self._redraw()

    def isPlaceholderShown(self) -> bool:
        """True while nothing has been typed."""
        return self._text == ''

    def getFocusKey(self) -> str:
        """The highlighted key (a character, or KeyboardInput.DEL)."""
        return self._rows[self._focus_row][self._focus_idx][0]

    # -----------------------------------------------------------------
    # Navigation
    # -----------------------------------------------------------------

    def moveLeft(self):
        row = self._rows[self._focus_row]
        self._focus_idx = (self._focus_idx - 1) % len(row)
        self._afterMove()

    def moveRight(self):
        row = self._rows[self._focus_row]
        self._focus_idx = (self._focus_idx + 1) % len(row)
        self._afterMove()

    def moveUp(self):
        self._moveRow(-1)

    def moveDown(self):
        self._moveRow(1)

    def _moveRow(self, step):
        col = self._startCol(self._focus_row, self._focus_idx)
        self._focus_row = (self._focus_row + step) % len(self._rows)
        self._focus_idx = self._idxAtCol(self._focus_row, col)
        self._afterMove()

    def _afterMove(self):
        # Keep the focused row inside the visible window
        if self._focus_row < self._first_row:
            self._first_row = self._focus_row
        elif self._focus_row >= self._first_row + self._visible_rows:
            self._first_row = self._focus_row - self._visible_rows + 1
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Typing
    # -----------------------------------------------------------------

    def press(self):
        """Type the highlighted character, or delete one on DEL."""
        key = self.getFocusKey()
        if key == self.DEL:
            self._text = self._text[:-1]
        elif len(self._text) < self._max_len:
            self._text += key
        if self._showing:
            self._redraw()

    # -----------------------------------------------------------------
    # Visibility
    # -----------------------------------------------------------------

    def show(self):
        """Render the preview and keys on the canvas."""
        self._showing = True
        self._redraw()

    def hide(self):
        """Remove all keyboard items from the canvas."""
        self._showing = False
        self._clear()

    def _clear(self):
        self._canvas.delete(self._tag_preview)
        self._canvas.delete(self._tag_key)
        self._canvas.delete(self._tag_label)

    # -----------------------------------------------------------------
    # Internal rendering
    # -----------------------------------------------------------------

    def _previewText(self, text, max_chars):
        """Tail of *text* that fits, with a leading '..' when cut."""
        if len(text) <= max_chars:
            return text
        return '..' + text[-(max_chars - 2):]

    def _redraw(self):
        """Clear and redraw the preview box and visible key rows."""
        self._clear()
        if not self._showing:
            return

        font_spec = resources.get_font(12)

        # Preview box
        px0 = self._x + 8
        px1 = self._x + SCREEN_W - 8
        py0 = self._y + self.GAP
        py1 = py0 + self.PREVIEW_H
        self._canvas.create_rectangle(
            px0, py0, px1, py1,
            fill=INPUT_BG_COLOR,
            outline=self.KEY_OUTLINE,
            width=1,
            tags=self._tag_preview,
        )
        max_chars = max(4, (px1 - px0 - 8) // 8)
        if self._text:
            shown = self._previewText(self._text + '_', max_chars)
            color = INPUT_DATA_COLOR
        else:
            shown = self._previewText(self._placeholder, max_chars)
            color = self.PLACEHOLDER_COLOR
        self._canvas.create_text(
            px0 + 4, (py0 + py1) // 2,
            text=shown,
            fill=color,
            font=font_spec,
            anchor='w',
            tags=self._tag_preview,
        )

        # Key grid (visible rows only)
        del_label = resources.get_str('kb_del')
        last = min(len(self._rows), self._first_row + self._visible_rows)
        for r in range(self._first_row, last):
            by = self._grid_y0 + (r - self._first_row) * self._cell_h
            col = 0
            for i, (key, span) in enumerate(self._rows[r]):
                bx = self._grid_x0 + col * self._cell_w
                bx2 = bx + span * self._cell_w
                is_focused = (r == self._focus_row and i == self._focus_idx)
                self._canvas.create_rectangle(
                    bx, by, bx2, by + self._cell_h,
                    fill=INPUT_HIGHLIGHT_COLOR if is_focused else INPUT_BG_COLOR,
                    outline=self.KEY_OUTLINE,
                    width=1,
                    tags=self._tag_key,
                )
                self._canvas.create_text(
                    (bx + bx2) // 2, by + self._cell_h // 2,
                    text=del_label if key == self.DEL else key,
                    fill=INPUT_DATA_COLOR,
                    font=font_spec,
                    anchor='center',
                    tags=self._tag_label,
                )
                col += span


# =====================================================================
# SimFields — Simulation input fields (gray box per field)
# =====================================================================

class SimFields:
    """Simulation input fields matching real device rendering.

    Ground truth (FB captures simulation_multi_20260403):
      state_075 (AWID): gray boxes with "Format: 40 <", "FC: 2001", "CN: 13371337"
      state_005 (Nedap): "Subtype: 15 <", "Code: 999", "ID: 99999"
      state_050 (FDX-B): "Country: 999 <", "NC: 112233445566"
      state_004 (M1 S50 1k): "UID: 12345678"

    Each field: gray rounded-rect box, label left inside, value right inside.
    Focus arrow "<" on right side of focused field.
    OK enters/exits edit. UP/DOWN change digit. LEFT/RIGHT move cursor.
    """

    # Layout constants from FB pixel measurements (simulation_multi_20260403)
    # Box dimensions vary by content:
    #   AWID 3 fields: x=40-199 (159px), h=29, gap=10
    #   FDX-B 2 fields: x=20-199 (179px), h=29, gap=10
    #   M1 S50 1 field: x=10-229 (219px), h=39
    # Box bg: RGB(216,216,216) = #D8D8D8, NO border
    BOX_RIGHT = 199       # right edge consistent for multi-field
    BOX_H = 26
    BOX_GAP = 10          # user spec: 10px gap between boxes
    BOX_COLOR = '#F8FCF8'  # user spec: editable area bg #f8fcf8
    BOX_EDIT_COLOR = '#F0F4F0'
    LABEL_COLOR = '#000000'
    VALUE_COLOR = '#1C1C28'
    FOCUS_ARROW = '<'
    FONT_LABEL = ('mononoki', 14)       # user spec: same as content font (36% bigger = 14pt)
    FONT_VALUE = ('mononoki', 11, 'bold')  # user spec: 1pt larger than base 10
    FONT_ARROW = ('mononoki', 16)       # user spec: 65% larger (10 * 1.65 ≈ 16)

    _DEC_CHARS = '0123456789'
    _HEX_CHARS = '0123456789ABCDEF'

    def __init__(self, canvas, y_start=65):
        self._canvas = canvas
        self._y_start = y_start
        self._fields = []       # list of (label, chars, fmt, max_val)
        self._focus_idx = 0
        self._editing = False
        self._cursor = 0        # cursor position within value during edit
        self._showing = False
        self._tag = createTag(self, 'simfields')

    def addField(self, label, default, fmt, max_val):
        """Add a field row.

        Args:
            label: Field label (e.g. "UID:", "FC:")
            default: Default value string
            fmt: 'hex' or 'dec' or 'sel'
            max_val: For hex=char count, dec=max int, sel=max int
        """
        if fmt == 'hex':
            length = max_val
            chars = list(default[:length].ljust(length, '0').upper())
        elif fmt == 'dec':
            length = len(default)
            chars = list(default[:length])
        else:  # sel
            chars = list(default[:1])
            length = 1
        self._fields.append({
            'label': label,
            'chars': chars,
            'fmt': fmt,
            'max_val': max_val,
            'length': length,
        })

    def show(self):
        self._showing = True
        self._redraw()

    def hide(self):
        self._showing = False
        self._canvas.delete(self._tag)

    def setFocus(self, idx):
        self._focus_idx = max(0, min(idx, len(self._fields) - 1))
        self._cursor = 0
        if self._showing:
            self._redraw()

    def focusNext(self):
        if self._focus_idx < len(self._fields) - 1:
            self._focus_idx += 1
            self._cursor = 0
            if self._showing:
                self._redraw()

    def focusPrev(self):
        if self._focus_idx > 0:
            self._focus_idx -= 1
            self._cursor = 0
            if self._showing:
                self._redraw()

    def enterEdit(self):
        self._editing = True
        self._cursor = 0
        if self._showing:
            self._redraw()

    def exitEdit(self):
        self._editing = False
        if self._showing:
            self._redraw()

    @property
    def editing(self):
        return self._editing

    def cursorRight(self):
        if not self._editing:
            return
        f = self._fields[self._focus_idx]
        if self._cursor < f['length'] - 1:
            self._cursor += 1
            if self._showing:
                self._redraw()

    def cursorLeft(self):
        if not self._editing:
            return
        if self._cursor > 0:
            self._cursor -= 1
            if self._showing:
                self._redraw()

    def rollUp(self):
        if not self._editing:
            return
        f = self._fields[self._focus_idx]
        ch = f['chars'][self._cursor]
        if f['fmt'] == 'hex':
            idx = self._HEX_CHARS.find(ch.upper())
            if idx < 0:
                idx = 0
            f['chars'][self._cursor] = self._HEX_CHARS[(idx + 1) % 16]
        elif f['fmt'] == 'dec':
            idx = self._DEC_CHARS.find(ch)
            if idx < 0:
                idx = 0
            f['chars'][self._cursor] = self._DEC_CHARS[(idx + 1) % 10]
        if self._showing:
            self._redraw()

    def rollDown(self):
        if not self._editing:
            return
        f = self._fields[self._focus_idx]
        ch = f['chars'][self._cursor]
        if f['fmt'] == 'hex':
            idx = self._HEX_CHARS.find(ch.upper())
            if idx < 0:
                idx = 0
            f['chars'][self._cursor] = self._HEX_CHARS[(idx - 1) % 16]
        elif f['fmt'] == 'dec':
            idx = self._DEC_CHARS.find(ch)
            if idx < 0:
                idx = 0
            f['chars'][self._cursor] = self._DEC_CHARS[(idx - 1) % 10]
        if self._showing:
            self._redraw()

    def getValue(self, idx):
        """Get the current value string for field at index."""
        if idx < 0 or idx >= len(self._fields):
            return ''
        return ''.join(self._fields[idx]['chars']).strip()

    def getAllValues(self):
        """Get all field values as a list of strings."""
        return [self.getValue(i) for i in range(len(self._fields))]

    def fieldCount(self):
        return len(self._fields)

    def _calcBoxWidth(self, f):
        """Calculate box width based on content.

        FB measurements:
          1 field (M1 S50, UL): x=10-229, width=219
          2 fields (FDX-B): x=20-199, width=179
          3 fields (AWID, Nedap): x=40-199, width=159
        Box width shrinks for more fields. Right edge ~199 for multi.
        """
        n = len(self._fields)
        if n <= 1:
            return 219  # single field spans wide
        elif n == 2:
            return 179
        else:
            return 159

    def _calcBoxX(self, box_w):
        """Calculate box left x, centered relative to right edge ~199."""
        if len(self._fields) <= 1:
            return 10   # single field starts left
        return self.BOX_RIGHT - box_w

    # Select Box / Input Field constants
    SELECT_BG = '#D8D8D8'     # outer Select Box background
    SELECT_PAD = 3            # Select Box internal padding/gutter
    INPUT_BG = '#F8FCF8'      # inner Input Field background
    INPUT_PAD_X = 7           # Input Field internal x-padding
    INPUT_PAD_Y = 6           # Input Field internal y-padding

    def _redraw(self):
        self._canvas.delete(self._tag)
        y = self._y_start
        for i, f in enumerate(self._fields):
            is_focused = (i == self._focus_idx)
            is_editing = is_focused and self._editing

            box_w = self._calcBoxWidth(f)
            box_x = self._calcBoxX(box_w)

            # --- Select Box (outer gray container) ---
            self._canvas.create_rectangle(
                box_x, y, box_x + box_w, y + self.BOX_H,
                fill=self.SELECT_BG, outline='',
                tags=self._tag)

            # Label (inside Select Box, left of Input Field)
            self._canvas.create_text(
                box_x + 8, y + self.BOX_H // 2,
                text=f['label'], fill=self.LABEL_COLOR,
                font=self.FONT_LABEL, anchor='w',
                tags=self._tag)

            # --- Input Field (inner white box, sized to content) ---
            # Width grows with value content (real device: dynamic sizing)
            val_str = ''.join(f['chars'])
            char_w = 8  # approx char width at 11pt bold
            val_text_w = len(val_str) * char_w
            input_w = val_text_w + 2 * self.INPUT_PAD_X
            input_h = self.BOX_H - 2 * self.SELECT_PAD
            input_y = y + self.SELECT_PAD
            # Right-align Input Field within Select Box
            input_x = box_x + box_w - self.SELECT_PAD - input_w

            # Input Field background
            self._canvas.create_rectangle(
                input_x, input_y, input_x + input_w, input_y + input_h,
                fill=self.INPUT_BG, outline='',
                tags=self._tag)

            # Edit cursor — bg highlight on active digit BEFORE text
            # Ground truth: FB state_015 (Nedap "Code: 899") — "8" digit
            # has #C4C9C4 background, rest is #F8FCF8
            if is_editing:
                val_left = input_x + self.INPUT_PAD_X
                cx = val_left + self._cursor * char_w
                self._canvas.create_rectangle(
                    cx, input_y + 1, cx + char_w, input_y + input_h - 1,
                    fill='#C4C9C4', outline='',
                    tags=self._tag)

            # Value text (centered in Input Field) — drawn AFTER cursor bg
            self._canvas.create_text(
                input_x + input_w // 2,
                input_y + input_h // 2,
                text=val_str, fill=self.VALUE_COLOR,
                font=self.FONT_VALUE, anchor='center',
                tags=self._tag)

            # Focus arrow "<" right of Select Box — multi-field only
            if is_focused and len(self._fields) > 1:
                self._canvas.create_text(
                    box_x + box_w + 4, y + self.BOX_H // 2,
                    text=self.FOCUS_ARROW, fill='#404050',
                    font=self.FONT_ARROW, anchor='w',
                    tags=self._tag)

            y += self.BOX_H + self.BOX_GAP


# =====================================================================
# SlidingToggle
# =====================================================================

class SlidingToggle:
    """Sliding toggle switch widget — canvas-based ON/OFF control.

    Renders a track (rounded rectangle via overlapping shapes) with a
    circular thumb that slides between left (OFF) and right (ON) positions.

    Dimensions:
        Track: 46px wide, 22px tall, with rounded ends
        Thumb: 18px diameter white circle

    Colors:
        OFF: Track fill #666666 (grey), thumb on LEFT
        ON:  Track fill COLOR_ACCENT (#1C6AEB blue), thumb on RIGHT
    """

    TRACK_W = 46
    TRACK_H = 22
    THUMB_D = 18
    TRACK_RADIUS = TRACK_H // 2  # 11px — fully rounded ends
    THUMB_MARGIN = (TRACK_H - THUMB_D) // 2  # 2px inset

    COLOR_OFF = '#666666'
    COLOR_ON = COLOR_ACCENT  # #1C6AEB from _constants.py

    def __init__(self, canvas, x, y, initial_state=False, on_change=None):
        """Create a sliding toggle at position (x, y).

        Args:
            canvas: tkinter Canvas (or MockCanvas for tests).
            x: Left edge of the toggle track.
            y: Top edge of the toggle track.
            initial_state: True for ON, False for OFF.
            on_change: Optional callback(new_state: bool) called after toggle.
        """
        self._canvas = canvas
        self._x = x
        self._y = y
        self._state = bool(initial_state)
        self._on_change = on_change

        # Canvas tags for cleanup
        self._tag_track = createTag(self, 'toggle_track')
        self._tag_thumb = createTag(self, 'toggle_thumb')

        self._draw()

    def _draw(self):
        """Render the toggle in its current state."""
        canvas = self._canvas
        x, y = self._x, self._y
        r = self.TRACK_RADIUS
        w = self.TRACK_W
        h = self.TRACK_H

        # Clear previous items
        canvas.delete(self._tag_track)
        canvas.delete(self._tag_thumb)

        track_color = self.COLOR_ON if self._state else self.COLOR_OFF

        # --- Track: rounded rectangle via left circle + center rect + right circle ---
        # Left rounded end
        canvas.create_oval(
            x, y, x + h, y + h,
            fill=track_color, outline='',
            tags=self._tag_track,
        )
        # Right rounded end
        canvas.create_oval(
            x + w - h, y, x + w, y + h,
            fill=track_color, outline='',
            tags=self._tag_track,
        )
        # Center rectangle (connects the two circles)
        canvas.create_rectangle(
            x + r, y, x + w - r, y + h,
            fill=track_color, outline='',
            tags=self._tag_track,
        )

        # --- Thumb: white circle ---
        m = self.THUMB_MARGIN
        d = self.THUMB_D
        if self._state:
            # ON: thumb on right side
            tx = x + w - m - d
        else:
            # OFF: thumb on left side
            tx = x + m
        ty = y + m

        canvas.create_oval(
            tx, ty, tx + d, ty + d,
            fill='white', outline='',
            tags=self._tag_thumb,
        )

    def toggle(self):
        """Switch state and redraw. Calls on_change callback."""
        self._state = not self._state
        self._draw()
        if self._on_change is not None:
            self._on_change(self._state)

    def set_state(self, state):
        """Set state without triggering callback.

        Args:
            state: bool — True for ON, False for OFF.
        """
        new_state = bool(state)
        if new_state != self._state:
            self._state = new_state
            self._draw()

    def get_state(self):
        """Return current state.

        Returns:
            bool: True if ON, False if OFF.
        """
        return self._state

    def destroy(self):
        """Remove all canvas items."""
        self._canvas.delete(self._tag_track)
        self._canvas.delete(self._tag_thumb)
