# -*- coding: utf-8 -*-
"""
TXT 小说阅读器（Kivy / Android）
"""
import os
import re
import json
import time
import hashlib
import traceback
from kivy.config import Config

# 安卓渲染优化：强制使用 GPU 最优后端
if platform := __import__('kivy.utils', fromlist=['platform']).platform:
    if platform == 'android':
        Config.set('graphics', 'multisamples', '0') # 关闭多重采样，极大降低 GPU 负担

import traceback

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.properties import NumericProperty, BooleanProperty, ListProperty
from kivy.vector import Vector
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.popup import Popup
from kivy.uix.slider import Slider
from kivy.graphics import Color, Rectangle
from kivy.utils import platform, get_color_from_hex

IS_ANDROID = (platform == 'android')
if not IS_ANDROID:
    try:
        Window.size = (420, 760)
    except Exception:
        pass


# ============================================================
# 中文字体
# ============================================================
def _register_cjk_font():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = []
    for fn in ('NotoSansSC-Regular.otf', 'SourceHanSansCN-Regular.otf',
               'NotoSansCJK-Regular.ttc', 'DroidSansFallback.ttf',
               'msyh.ttf', 'msyh.ttc', 'simhei.ttf'):
        candidates.append(os.path.join(here, 'fonts', fn))
    if platform == 'win':
        win_fonts = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
        candidates += [
            os.path.join(win_fonts, 'simhei.ttf'),
            os.path.join(win_fonts, 'msyh.ttc'),
            os.path.join(win_fonts, 'simkai.ttf'),
            os.path.join(win_fonts, 'simsun.ttc'),
        ]
    if platform == 'macosx':
        candidates += ['/System/Library/Fonts/PingFang.ttc']
    if platform == 'linux':
        candidates += ['/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
                       '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    if IS_ANDROID:
        candidates += [
            '/system/fonts/NotoSansCJK-Regular.ttc',
            '/system/fonts/NotoSansCJKsc-Regular.otf',
            '/system/fonts/NotoSansSC-Regular.otf',
            '/system/fonts/DroidSansFallbackFull.ttf',
            '/system/fonts/DroidSansFallback.ttf',
        ]
    for p in candidates:
        if p and os.path.exists(p):
            try:
                LabelBase.register(name='CJK', fn_regular=p)
                print('[font] using', p)
                return True
            except Exception as e:
                print('[font] fail', p, e)
    print('[font] WARNING: no CJK font found')
    return False


FONT_NAME = 'CJK' if _register_cjk_font() else 'Roboto'


def L(text='', **kw):
    kw.setdefault('font_name', FONT_NAME)
    return Label(text=text, **kw)


def B(text='', **kw):
    kw.setdefault('font_name', FONT_NAME)
    kw.setdefault('background_normal', '')
    kw.setdefault('background_color', (0.25, 0.55, 0.85, 1))
    kw.setdefault('color', (1, 1, 1, 1))
    return Button(text=text, **kw)


# ============================================================
# 主题
# ============================================================
THEMES = [
    {'key': 'sepia', 'name': '羊皮纸', 'bg': '#F5ECD8', 'fg': '#5B4636'},
    {'key': 'light', 'name': '明亮',   'bg': '#FFFFFF', 'fg': '#222222'},
    {'key': 'green', 'name': '护眼绿', 'bg': '#C7EDCC', 'fg': '#2F3A2F'},
    {'key': 'gray',  'name': '淡灰',   'bg': '#E8E8E8', 'fg': '#333333'},
    {'key': 'dark',  'name': '夜间',   'bg': '#1A1A1A', 'fg': '#B8B8B8'},
    {'key': 'navy',  'name': '深蓝',   'bg': '#0F1E2E', 'fg': '#C9D6E3'},
]
THEME_MAP = {t['key']: t for t in THEMES}
DARK_THEMES = {'dark', 'navy'}


# ============================================================
# Toast
# ============================================================
_toast = None
def toast(msg, duration=2.5):
    global _toast
    try:
        if _toast:
            _toast.dismiss()
    except Exception:
        pass
    try:
        lbl = L(text=msg, halign='center', valign='middle')
        lbl.text_size = (Window.width * 0.8, None)
        lbl.bind(texture_size=lambda *a: setattr(lbl, 'height', lbl.texture_size[1]))
        
        pop = Popup(title='', separator_height=0, title_font=FONT_NAME,
                    content=lbl,
                    size_hint=(0.85, None), height=dp(100), auto_dismiss=True)
        _toast = pop
        pop.open()
        Clock.schedule_once(lambda dt: pop.dismiss(), duration)
    except Exception as e:
        print('[toast error]', e)


# ============================================================
# 章节解析
# ============================================================
_CHAPTER_PATTERNS = [
    r'^\s{0,8}(第[0-9零一二三四五六七八九十百千万两〇]{1,12}[章回节卷集部篇][^\n]{0,40})\s*$',
    r'^\s{0,8}(序章[^\n]{0,40})\s*$',
    r'^\s{0,8}(楔子[^\n]{0,40})\s*$',
    r'^\s{0,8}(引子[^\n]{0,40})\s*$',
    r'^\s{0,8}(番外[^\n]{0,40})\s*$',
    r'^\s{0,8}(Chapter\s+\d+[^\n]{0,40})\s*$',
]
_CHAPTER_RE = re.compile('|'.join('(%s)' % p for p in _CHAPTER_PATTERNS), re.MULTILINE)


def parse_chapters(text):
    chapters = []
    for m in _CHAPTER_RE.finditer(text):
        title = m.group(0).strip()
        if not title:
            continue
        chapters.append({'title': title, 'start': m.start()})
    if not chapters:
        return [{'title': '正文', 'start': 0}]
    if chapters[0]['start'] > 0 and text[:chapters[0]['start']].strip():
        chapters.insert(0, {'title': '开始', 'start': 0})
    else:
        chapters[0]['start'] = 0
    return chapters


def split_paragraphs(text):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    return [ln.strip() for ln in text.split('\n') if ln.strip()]


def decode_bytes(data):
    for enc in ('utf-8', 'gb18030', 'utf-16', 'big5'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', errors='ignore')


# ============================================================
# 数据模型
# ============================================================
class Book:
    def __init__(self, d):
        self.id = d.get('id', '')
        self.title = d.get('title', '未命名')
        self.filename = d.get('filename', '')
        self.chapters = d.get('chapters', [{'title': '正文', 'start': 0}])
        self.progress = d.get('progress', {'chapter': 0, 'scroll': 1.0})
        self.theme = d.get('theme', 'sepia')
        self.font_size = d.get('font_size', 18)
        self.line_spacing = float(d.get('line_spacing', 1.2))
        self.bg_image = d.get('bg_image', '')

    def to_dict(self):
        return {
            'id': self.id, 'title': self.title, 'filename': self.filename,
            'chapters': self.chapters, 'progress': self.progress,
            'theme': self.theme, 'font_size': self.font_size,
            'line_spacing': self.line_spacing,
            'bg_image': self.bg_image,
        }


# ============================================================
# TTS
# ============================================================
_TTS_OK = False
if IS_ANDROID:
    try:
        from jnius import autoclass, cast, PythonJavaClass, java_method
        from android import mActivity
        _TTS_OK = True
    except Exception as e:
        print('pyjnius import fail:', e)


if _TTS_OK:
    class _InitListener(PythonJavaClass):
        __javainterfaces__ = ['android/speech/tts/TextToSpeech$OnInitListener']
        __javacontext__ = 'app'
        def __init__(self, cb):
            super().__init__()
            self._cb = cb
        @java_method('(I)V')
        def onInit(self, status):
            self._cb(status)

    class _UttListener(PythonJavaClass):
        __javainterfaces__ = ['android/speech/tts/UtteranceProgressListener']
        __javacontext__ = 'app'
        def __init__(self, on_done):
            super().__init__()
            self._on_done = on_done
        @java_method('(Ljava/lang/String;)V')
        def onStart(self, utteranceId): pass
        @java_method('(Ljava/lang/String;)V')
        def onDone(self, utteranceId):
            self._on_done(utteranceId)
        @java_method('(Ljava/lang/String;I)V')
        def onError(self, utteranceId, errorCode):
            self._on_done(utteranceId)


class TTSEngine:
    def __init__(self):
        self.available = _TTS_OK
        self.ready = False
        self._tts = None
        self._init_l = None
        self._utt_l = None
        self.on_utterance_done = None
        self.error_msg = ""

    def init(self):
        if not self.available:
            return
        try:
            TextToSpeech = autoclass('android.speech.tts.TextToSpeech')
            self._init_l = _InitListener(self._on_init)
            self._tts = TextToSpeech(mActivity, self._init_l)
            UttListener = autoclass('android.speech.tts.UtteranceProgressListener')
            self._utt_l = _UttListener(self._on_done)
            self._tts.setOnUtteranceProgressListener(
                cast(UttListener, self._utt_l))
        except Exception as e:
            self.available = False
            self.error_msg = "TTS初始化异常: %s" % e
            print('TTS init error:', e)

    def _on_init(self, status):
        def _do(dt):
            if status != 0:
                self.available = False
                self.error_msg = "初始化失败(代码: %d)" % status
                return
            try:
                Locale = autoclass('java.util.Locale')
                r1 = self._tts.setLanguage(Locale.SIMPLIFIED_CHINESE)
                if r1 < 0:
                    r2 = self._tts.setLanguage(Locale.CHINA)
                    if r2 < 0:
                        self._tts.setLanguage(Locale.CHINESE)
                
                if self._tts.isLanguageAvailable(Locale.SIMPLIFIED_CHINESE) < 0:
                    self.available = False
                    self.error_msg = "手机缺少中文语音包，请去系统设置下载"
                    return

                self._tts.setSpeechRate(1.0)
                self._tts.setPitch(1.0)
                self.ready = True
            except Exception as e:
                self.error_msg = "设置语言异常: %s" % e
                print('TTS setLanguage error:', e)
        Clock.schedule_once(_do, 0)

    def _on_done(self, utteranceId):
        cb = self.on_utterance_done
        if cb:
            Clock.schedule_once(lambda dt: cb(utteranceId), 0)

    def speak(self, text, uid='u'):
        if not (self._tts and self.ready):
            return False
        try:
            self._tts.speak(text, 0, None, uid)
            return True
        except Exception as e:
            print('speak error:', e)
            return False

    def stop(self):
        if self._tts:
            try: self._tts.stop()
            except Exception: pass

    def shutdown(self):
        if self._tts:
            try:
                self._tts.stop()
                self._tts.shutdown()
            except Exception:
                pass
            self._tts = None
            self.ready = False


# ============================================================
# 段落 Label（支持长按，性能更好）
# ============================================================
class ParagraphLabel(ButtonBehavior, Label):
    index = NumericProperty(-1)
    selected = BooleanProperty(False)
    
    normal_color = ListProperty([0, 0, 0, 1])
    highlight_color = ListProperty([0.85, 0.2, 0.2, 1])

    def __init__(self, **kw):
        kw.setdefault('font_name', FONT_NAME)
        kw.setdefault('halign', 'left')
        kw.setdefault('valign', 'top')
        kw.setdefault('size_hint_x', 1)
        kw.setdefault('size_hint_y', None)
        kw.setdefault('line_height', 1.2)
        super().__init__(**kw)
        
        self.register_event_type('on_long_press')
        self._long_press_ev = None
        self._start_pos = None

        self.bind(width=self._sync_text_size,
                  texture_size=self._sync_height,
                  selected=self._sync_hl)
        self._sync_text_size()

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._start_pos = touch.pos
            # 1.5 秒长按判定
            self._long_press_ev = Clock.schedule_once(self._trigger_long_press, 1.5)
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if self._start_pos:
            # 滑动距离超过 15 像素则取消长按，绝不误触
            if Vector(touch.pos).distance(self._start_pos) > 15:
                self._cancel_long_press()
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        self._cancel_long_press()
        return super().on_touch_up(touch)

    def _cancel_long_press(self):
        if self._long_press_ev:
            self._long_press_ev.cancel()
            self._long_press_ev = None
        self._start_pos = None

    def _trigger_long_press(self, dt):
        self._cancel_long_press()
        self.dispatch('on_long_press')

    def on_long_press(self, *args):
        pass

    def _sync_text_size(self, *a):
        if self.width > 0:
            self.text_size = (self.width, None)

    def _sync_height(self, *a):
        self.height = max(self.texture_size[1], dp(22))

    def _sync_hl(self, *a):
        if self.selected:
            self.color = self.highlight_color
        else:
            self.color = self.normal_color


# ============================================================
# 书架条目
# ============================================================
class _OpenArea(ButtonBehavior, BoxLayout):
    def __init__(self, book, on_open, **kw):
        super().__init__(**kw)
        self.orientation = 'vertical'
        self.padding = (dp(14), dp(8))
        self.spacing = dp(2)
        self.bind(on_release=lambda *a: on_open(book))
        prog = book.progress or {}
        ch_idx = prog.get('chapter', 0)
        ch_title = ''
        if book.chapters and 0 <= ch_idx < len(book.chapters):
            ch_title = book.chapters[ch_idx].get('title', '')
        self.add_widget(L(text=book.title, bold=True, font_size=sp(17),
                          color=(0.15, 0.15, 0.15, 1),
                          halign='left', valign='middle',
                          size_hint_y=0.6,
                          text_size=(None, None)))
        self.add_widget(L(text='已读：%s' % (ch_title or '未开始'),
                          font_size=sp(12), color=(0.5, 0.5, 0.5, 1),
                          halign='left', valign='middle',
                          size_hint_y=0.4))


class BookItem(BoxLayout):
    def __init__(self, book, on_open, on_delete, **kw):
        super().__init__(**kw)
        self.book = book
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = dp(78)
        self.spacing = 0
        self.padding = 0
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync, size=self._sync)
        self.add_widget(_OpenArea(book, on_open, size_hint_x=1))
        del_btn = B(text='删除',
                    size_hint=(None, 1), width=dp(64),
                    font_size=sp(13),
                    background_color=(0.85, 0.3, 0.3, 1),
                    color=(1, 1, 1, 1))
        del_btn.bind(on_release=lambda *a: on_delete(book))
        self.add_widget(del_btn)

    def _sync(self, *a):
        self._rect.pos = self.pos
        self._rect.size = self.size


# ============================================================
# 书架页
# ============================================================
class LibraryScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.app = App.get_running_app()
        with self.canvas.before:
            Color(*get_color_from_hex('#F0F0F0'))
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        root = BoxLayout(orientation='vertical')
        top = BoxLayout(size_hint_y=None, height=dp(52), padding=(dp(10), 0),
                        spacing=dp(4))
        top.add_widget(L(text='我的书架', font_size=sp(20), bold=True,
                         halign='left', valign='middle',
                         text_size=(None, None)))
        top.add_widget(B(text='日志', size_hint=(None, 1), width=dp(50),
                         font_size=sp(12),
                         background_color=(0.6, 0.6, 0.6, 1),
                         on_release=self._show_log))
        top.add_widget(B(text='+ 导入', size_hint=(None, 1), width=dp(80),
                         font_size=sp(14),
                         on_release=lambda *a: self.app.pick_file()))
        root.add_widget(top)

        self.sv = ScrollView(scroll_timeout=100, scroll_distance=dp(20))
        self.list_box = GridLayout(cols=1, spacing=dp(2), size_hint_y=None,
                                   padding=(0, dp(4)))
        self.list_box.bind(minimum_height=self.list_box.setter('height'))
        self.sv.add_widget(self.list_box)
        root.add_widget(self.sv)
        self.add_widget(root)

    def _sync_bg(self, *a):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def _show_log(self):
        path = getattr(self.app, '_debug_log_path', '')
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception as e:
            content = '（无法读取日志: %s）' % e
        
        content = re.sub(r'[^\x20-\x7E\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\n\r\t]', '', content)
        if not content.strip():
            content = '（日志为空）'
        if len(content) > 2000:
            content = '...(前文省略)...\n' + content[-2000:]

        popup = Popup(title='调试日志', title_font=FONT_NAME, size_hint=(0.95, 0.85))
        box = BoxLayout(orientation='vertical', spacing=dp(4), padding=dp(6))
        sv = ScrollView()
        
        lbl = L(text=content, halign='left', valign='top', size_hint_y=None, font_size=sp(11), color=(0,0,0,1))
        lbl.text_size = (Window.width * 0.85, None)
        lbl.bind(texture_size=lambda *a: setattr(lbl, 'height', lbl.texture_size[1]))
        
        sv.add_widget(lbl)
        box.add_widget(sv)
        box.add_widget(B(text='关闭', size_hint_y=None, height=dp(44),
                         on_release=lambda *a: popup.dismiss()))
        popup.content = box
        popup.open()

    def refresh(self):
        self.list_box.clear_widgets()
        books = self.app.library
        if not books:
            self.list_box.add_widget(
                L(text='书架空空如也\n点击右上角「+ 导入」添加小说',
                  halign='center', valign='middle', font_size=sp(15),
                  color=(0.55, 0.55, 0.55, 1), size_hint_y=None,
                  height=dp(180), text_size=(Window.width, None)))
            return
        for book in books:
            self.list_box.add_widget(
                BookItem(book, self._open, self._confirm_delete))

    def _open(self, book):
        self.app.reader_screen.open_book(book)
        self.app.sm.transition = SlideTransition(direction='left')
        self.app.sm.current = 'reader'

    def _confirm_delete(self, book):
        content = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(12))
        content.add_widget(L(text='确定删除《%s》吗？\n删除后无法恢复。' % book.title,
                             halign='center', valign='middle',
                             text_size=(dp(280), None)))
        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        popup = Popup(title='删除书籍', title_font=FONT_NAME,
                      content=content, size_hint=(0.82, 0.32))
        btns.add_widget(B(text='取消',
                          background_color=(0.55, 0.55, 0.55, 1),
                          on_release=lambda *a: popup.dismiss()))
        def do_del(*a):
            popup.dismiss()
            self.app.delete_book(book)
        btns.add_widget(B(text='删除',
                          background_color=(0.85, 0.3, 0.3, 1),
                          on_release=do_del))
        content.add_widget(btns)
        popup.open()


# ============================================================
# 阅读页
# ============================================================
class ReaderScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.app = App.get_running_app()
        self.book = None
        self.book_text = ''
        self.chapters = []
        self.para_texts = []
        self.para_widgets = []
        self.current_chapter = 0
        self.selected_para = None
        self.tts_para = 0
        self.reading = False
        self._restoring = False
        self._auto_loading = False
        self._save_ev = None
        self._setting_save_ev = None
        
        self.tts = TTSEngine()
        self.tts.on_utterance_done = self._on_tts_done
        if self.tts.available:
            self.tts.init()
        self._build_ui()
        try:
            Window.bind(on_resize=self._on_window_resize)
        except Exception:
            pass

    def _build_ui(self):
        with self.canvas.before:
            self._bg_color = Color(1, 1, 1, 1)
            self._bg_rect = Rectangle(pos=self.pos, size=self.size)
            self._bg_img_color = Color(1, 1, 1, 0)
            self._bg_img_rect = Rectangle(pos=self.pos, size=self.size)
            self._bg_overlay_color = Color(0, 0, 0, 0)
            self._bg_overlay_rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        root = BoxLayout(orientation='vertical')
        self.top_bar = BoxLayout(size_hint_y=None, height=dp(50),
                                 padding=(dp(6), 0), spacing=dp(4))
        self.btn_back = B(text='←', size_hint=(None, 1), width=dp(46),
                          font_size=sp(20), background_color=(0, 0, 0, 0),
                          on_release=lambda *a: self._go_back())
        self.lbl_chapter = L(text='', font_size=sp(16), bold=True,
                             halign='left', valign='middle',
                             text_size=(None, None), shorten=True)
        self.btn_catalog = B(text='目录', size_hint=(None, 1), width=dp(58),
                             font_size=sp(13), background_color=(0, 0, 0, 0),
                             on_release=lambda *a: self.show_catalog())
        self.top_bar.add_widget(self.btn_back)
        self.top_bar.add_widget(self.lbl_chapter)
        self.top_bar.add_widget(self.btn_catalog)
        root.add_widget(self.top_bar)

        # 优化滚动性能：移除结尾动画，调小滑动灵敏度
        self.sv = ScrollView(
            do_scroll_x=False, 
            scroll_timeout=50, 
            scroll_distance=dp(10), 
            smooth_scroll_end=0
        )
        self.sv.bind(scroll_y=self._on_scroll)
        
        self.content = GridLayout(cols=1, spacing=dp(10),
                                  size_hint_y=None,
                                  padding=(dp(16), dp(14)))
        self.content.bind(minimum_height=self.content.setter('height'))
        self.sv.add_widget(self.content)
        root.add_widget(self.sv)

        self.bottom = BoxLayout(size_hint_y=None, height=dp(54),
                                padding=(dp(4), dp(6)), spacing=dp(4))
        self.btn_prev = B(text='上一章', font_size=sp(12),
                          on_release=lambda *a: self.chapter_step(-1))
        self.btn_read = B(text='朗读', font_size=sp(13),
                          background_color=(0.85, 0.45, 0.15, 1),
                          on_release=lambda *a: self.toggle_tts())
        self.btn_settings = B(text='设置', font_size=sp(12),
                              on_release=lambda *a: self.show_settings())
        self.btn_next = B(text='下一章', font_size=sp(12),
                          on_release=lambda *a: self.chapter_step(1))
        for w in (self.btn_prev, self.btn_read, self.btn_settings, self.btn_next):
            self.bottom.add_widget(w)
        root.add_widget(self.bottom)
        self.add_widget(root)

    def _sync_bg(self, *a):
        for rect in (self._bg_rect, self._bg_img_rect, self._bg_overlay_rect):
            rect.pos = self.pos
            rect.size = self.size

    def _on_window_resize(self, *args):
        if self._bg_img_rect.texture:
            self._apply_uv(self._bg_img_rect.texture)

    def _go_back(self):
        self.stop_tts()
        self.save_progress()
        self.app.library_screen.refresh()
        self.app.sm.transition = SlideTransition(direction='right')
        self.app.sm.current = 'library'

    def open_book(self, book):
        self.book = book
        path = os.path.join(self.app.user_data_dir, book.filename)
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.book_text = decode_bytes(data)
        except Exception as e:
            toast('读取失败: %s' % e)
            self.book_text = ''
        self.chapters = book.chapters or [{'title': '正文', 'start': 0}]
        self.apply_theme(book.theme)
        self.apply_font_size(book.font_size)
        self._update_bg_image()
        idx = book.progress.get('chapter', 0) if book.progress else 0
        if idx >= len(self.chapters):
            idx = 0
        scroll = book.progress.get('scroll', 1.0) if book.progress else 1.0
        self.load_chapter(idx, scroll)

    def load_chapter(self, idx, scroll=None, keep_tts=False):
        if not self.book:
            return
        if not keep_tts:
            self.stop_tts()
        self.current_chapter = idx
        ch = self.chapters[idx]
        start = ch['start']
        end = self.chapters[idx + 1]['start'] if idx + 1 < len(self.chapters) else len(self.book_text)
        text = self.book_text[start:end]
        self.lbl_chapter.text = ch['title']
        self.para_texts = split_paragraphs(text)
        self.selected_para = None
        self._render_paragraphs()
        
        # 确保切换章节后，强行回到顶部
        self._restoring = True
        target_scroll = 1.0 if scroll is None else scroll
        
        def _do_scroll(dt):
            self.sv.scroll_y = target_scroll
            self._restoring = False
            
        Clock.schedule_once(_do_scroll, 0.1)

    def _render_paragraphs(self):
        self.content.clear_widgets()
        self.para_widgets = []
        if not self.book:
            return
        theme = THEME_MAP.get(self.book.theme, THEMES[0])
        fg = get_color_from_hex(theme['fg'])
        
        for i, p in enumerate(self.para_texts):
            lbl = ParagraphLabel(
                text=p,
                font_size=sp(self.book.font_size),
                line_height=self.book.line_spacing,
                index=i,
            )
            lbl.normal_color = fg
            lbl.color = fg
            # 绑定长按事件
            lbl.bind(on_long_press=self._on_para_long_press)
            self.content.add_widget(lbl)
            self.para_widgets.append(lbl)

    def _on_para_long_press(self, lbl):
        if self.selected_para is not None and self.selected_para < len(self.para_widgets):
            self.para_widgets[self.selected_para].selected = False
        self.selected_para = lbl.index
        lbl.selected = True
        toast('已选择此段作为朗读起点', 1.5)

    def chapter_step(self, delta):
        idx = self.current_chapter + delta
        if 0 <= idx < len(self.chapters):
            # 强制回到章节开头
            self.load_chapter(idx, 1.0)
        else:
            toast('已经是%s了' % ('最后一章' if delta > 0 else '第一章'))

    def apply_theme(self, key):
        if not self.book:
            return
        t = THEME_MAP.get(key, THEMES[0])
        self.book.theme = t['key']
        bg = get_color_from_hex(t['bg'])
        fg = get_color_from_hex(t['fg'])
        self._bg_color.rgba = bg
        for lbl in self.para_widgets:
            lbl.normal_color = fg
            lbl.color = fg
        self.lbl_chapter.color = fg
        for b in (self.btn_back, self.btn_catalog):
            b.color = fg
        self._update_overlay()
        self.app.save_library()

    def apply_font_size(self, size):
        if not self.book:
            return
        size = int(size)
        self.book.font_size = size
        for lbl in self.para_widgets:
            lbl.font_size = sp(size)
        self.app.save_library()

    def apply_line_spacing(self, spacing):
        if not self.book:
            return
        try:
            spacing = round(float(spacing), 2)
        except Exception:
            return
        self.book.line_spacing = spacing
        for lbl in self.para_widgets:
            lbl.line_height = spacing
        if self._setting_save_ev:
            self._setting_save_ev.cancel()
        self._setting_save_ev = Clock.schedule_once(
            lambda dt: self.app.save_library(), 0.6)

    def set_bg_image(self, rel_path):
        if not self.book:
            return
        self.book.bg_image = rel_path or ''
        self._update_bg_image()
        self.app.save_library()

    def clear_bg_image(self):
        if not self.book:
            return
        old = self.book.bg_image
        self.book.bg_image = ''
        if old:
            try:
                p = os.path.join(self.app.user_data_dir, old)
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        self._update_bg_image()
        self.app.save_library()

    def _update_bg_image(self):
        if self.book and self.book.bg_image:
            path = os.path.join(self.app.user_data_dir, self.book.bg_image)
            if os.path.exists(path):
                try:
                    texture = CoreImage(path).texture
                    self._bg_img_rect.texture = texture
                    self._bg_img_color.rgba = (1, 1, 1, 1)
                    self._apply_uv(texture)
                    self._update_overlay()
                    return
                except Exception as e:
                    print('bg image load error:', e)
        self._bg_img_rect.texture = None
        self._bg_img_color.rgba = (1, 1, 1, 0)
        self._bg_overlay_color.rgba = (0, 0, 0, 0)

    def _apply_uv(self, texture):
        try:
            win_w, win_h = Window.size
            img_w, img_h = texture.size
            if img_w <= 0 or img_h <= 0 or win_w <= 0 or win_h <= 0:
                return
            win_ratio = win_w / win_h
            img_ratio = img_w / img_h
            if img_ratio > win_ratio:
                uv_w = win_ratio / img_ratio
                self._bg_img_rect.uvpos = ((1 - uv_w) / 2, 0)
                self._bg_img_rect.uvsize = (uv_w, 1)
            else:
                uv_h = img_ratio / win_ratio
                self._bg_img_rect.uvpos = (0, (1 - uv_h) / 2)
                self._bg_img_rect.uvsize = (1, uv_h)
        except Exception as e:
            print('apply uv error:', e)

    def _update_overlay(self):
        if not self.book:
            return
        if not self.book.bg_image:
            self._bg_overlay_color.rgba = (0, 0, 0, 0)
            return
        theme = THEME_MAP.get(self.book.theme, THEMES[0])
        if theme['key'] in DARK_THEMES:
            self._bg_overlay_color.rgba = (0, 0, 0, 0.45)
        else:
            self._bg_overlay_color.rgba = (1, 1, 1, 0.42)

    def _on_scroll(self, *a):
        if self._restoring or not self.book:
            return
            
        # 滚动到底部自动加载下一章
        if self.sv.scroll_y <= 0.01 and not getattr(self, '_auto_loading', False):
            self._auto_loading = True
            def auto_next(dt):
                self._auto_loading = False
                if self.current_chapter + 1 < len(self.chapters):
                    self.load_chapter(self.current_chapter + 1, 1.0)
            Clock.schedule_once(auto_next, 0.5)

        # 保存进度
        if self._save_ev:
            self._save_ev.cancel()
        self._save_ev = Clock.schedule_once(lambda dt: self.save_progress(), 0.8)

    def save_progress(self):
        if not self.book:
            return
        self.book.progress = {
            'chapter': self.current_chapter,
            'scroll': round(self.sv.scroll_y, 4),
        }
        self.app.save_library()

    def show_catalog(self):
        box = BoxLayout(orientation='vertical', spacing=dp(6), padding=dp(8))
        
        # 目录快速滚动条加粗
        sv = ScrollView(
            scroll_type=['bars', 'content'],
            bar_width=dp(20),
            bar_color=(0.3, 0.65, 0.9, 1),
            bar_inactive_color=(0.3, 0.65, 0.9, 0.5)
        )
        
        g = GridLayout(cols=1, size_hint_y=None, spacing=dp(2))
        g.bind(minimum_height=g.setter('height'))
        popup = Popup(title='目录（共 %d 章）' % len(self.chapters),
                      title_font=FONT_NAME, content=box, size_hint=(0.9, 0.85))
        def jump(i):
            popup.dismiss()
            self.load_chapter(i, 1.0)
        for i, ch in enumerate(self.chapters):
            btn = B(text=ch['title'], size_hint_y=None, height=dp(44),
                    font_size=sp(14), halign='left',
                    background_color=(0.92, 0.92, 0.92, 1),
                    color=(0.15, 0.15, 0.15, 1))
            btn.bind(on_release=lambda inst, i=i: jump(i))
            g.add_widget(btn)
        sv.add_widget(g)
        box.add_widget(sv)
        box.add_widget(B(text='关闭', size_hint_y=None, height=dp(44),
                         on_release=lambda *a: popup.dismiss()))
        popup.open()

    def show_settings(self):
        box = BoxLayout(orientation='vertical', spacing=dp(6), padding=dp(10))
        popup = Popup(title='阅读设置', title_font=FONT_NAME,
                      content=box, size_hint=(0.92, 0.88))
        sv = ScrollView()
        inner = BoxLayout(orientation='vertical', spacing=dp(10),
                          padding=(dp(6), dp(6)), size_hint_y=None)
        inner.bind(minimum_height=inner.setter('height'))
        sv.add_widget(inner)
        box.add_widget(sv)

        inner.add_widget(L(text='阅读背景（主题色）', font_size=sp(15),
                           size_hint_y=None, height=dp(30),
                           halign='left', text_size=(None, None)))
        grid = GridLayout(cols=3, spacing=dp(8), size_hint_y=None, height=dp(130))
        for t in THEMES:
            btn = B(text=t['name'], font_size=sp(14),
                    background_color=get_color_from_hex(t['bg']),
                    color=get_color_from_hex(t['fg']))
            btn.bind(on_release=lambda inst, k=t['key']: self.apply_theme(k))
            grid.add_widget(btn)
        inner.add_widget(grid)

        inner.add_widget(L(text='图片背景', font_size=sp(15),
                           size_hint_y=None, height=dp(30),
                           halign='left', text_size=(None, None)))
        img_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        img_row.add_widget(B(text='📷 选择图片', font_size=sp(14),
                             background_color=(0.3, 0.65, 0.9, 1),
                             on_release=lambda *a: self.app.pick_image()))
        img_row.add_widget(B(text='🗑 清除图片', font_size=sp(14),
                             background_color=(0.85, 0.3, 0.3, 1),
                             on_release=lambda *a: (self.clear_bg_image(),
                                                     toast('已清除图片背景', 1.0))))
        inner.add_widget(img_row)

        cur_bg = self.book.bg_image if self.book else ''
        inner.add_widget(L(text=('当前：%s' % cur_bg) if cur_bg else '当前：未使用图片',
                           font_size=sp(12), color=(0.5, 0.5, 0.5, 1),
                           size_hint_y=None, height=dp(20),
                           halign='left', text_size=(None, None)))

        fs_val = self.book.font_size if self.book else 18
        fs_lbl = L(text='字号  %d' % fs_val, font_size=sp(15),
                   size_hint_y=None, height=dp(30),
                   halign='left', text_size=(None, None))
        inner.add_widget(fs_lbl)
        slider_fs = Slider(min=12, max=34, value=fs_val, step=1,
                           size_hint_y=None, height=dp(40))
        def _on_fs(inst, v):
            v = int(v)
            fs_lbl.text = '字号  %d' % v
            self.apply_font_size(v)
        slider_fs.bind(value=_on_fs)
        inner.add_widget(slider_fs)

        ls_val = self.book.line_spacing if self.book else 1.2
        ls_lbl = L(text='行距  %.1fx' % ls_val, font_size=sp(15),
                   size_hint_y=None, height=dp(30),
                   halign='left', text_size=(None, None))
        inner.add_widget(ls_lbl)
        slider_ls = Slider(min=1.0, max=2.5, value=ls_val, step=0.1,
                           size_hint_y=None, height=dp(40))
        def _on_ls(inst, v):
            v = round(float(v), 2)
            ls_lbl.text = '行距  %.1fx' % v
            self.apply_line_spacing(v)
        slider_ls.bind(value=_on_ls)
        inner.add_widget(slider_ls)

        box.add_widget(B(text='关闭', size_hint_y=None, height=dp(44),
                         on_release=lambda *a: popup.dismiss()))
        popup.open()

    def open_tts_settings(self):
        try:
            Intent = autoclass('android.content.Intent')
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            intent = Intent('com.android.settings.TTS_SETTINGS')
            PythonActivity.mActivity.startActivity(intent)
            toast('正在跳转系统语音设置...', 2.0)
        except Exception as e:
            toast('无法打开系统设置，请手动去手机设置中寻找', 3.0)

    def toggle_tts(self):
        if self.reading:
            self.stop_tts()
            return
        
        if not self.tts.available:
            self.tts.init()
            if not self.tts.available:
                msg = getattr(self.tts, 'error_msg', '')
                if not msg:
                    msg = "手机 TTS 服务未开启"
                popup = Popup(title='语音功能不可用', title_font=FONT_NAME, size_hint=(0.85, 0.35))
                box = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(10))
                lbl = L(text="原因: %s\n\n请去手机系统设置中，确保已安装并启用了中文语音包。" % msg, halign='center')
                lbl.text_size = (Window.width * 0.7, None)
                box.add_widget(lbl)
                btn_layout = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
                btn_layout.add_widget(B(text='去系统设置', background_color=(0.3, 0.65, 0.9, 1), on_release=lambda *a: (popup.dismiss(), self.open_tts_settings())))
                btn_layout.add_widget(B(text='关闭', on_release=lambda *a: popup.dismiss()))
                box.add_widget(btn_layout)
                popup.content = box
                popup.open()
                return
                
        if not self.tts.ready:
            toast('引擎正在初始化，请稍等1秒再点', 2.0)
            self.tts.init()
            return

        if not self.para_texts:
            toast('当前章节没有可朗读内容')
            return
            
        self.reading = True
        self.btn_read.text = '停止'
        self.btn_read.background_color = (0.85, 0.2, 0.2, 1)
        self.tts_para = self.selected_para if self.selected_para is not None else 0
        self._speak_current()

    def _speak_current(self):
        if not self.reading:
            return
        n = len(self.para_texts)
        while self.tts_para < n and not self.para_texts[self.tts_para].strip():
            self.tts_para += 1
        if self.tts_para >= n:
            if self.current_chapter + 1 < len(self.chapters):
                self.load_chapter(self.current_chapter + 1, 1.0, keep_tts=True)
                self.tts_para = 0
                self.selected_para = None
                self.reading = True
                self.btn_read.text = '停止'
                self.btn_read.background_color = (0.85, 0.2, 0.2, 1)
                Clock.schedule_once(lambda dt: self._speak_current(), 0.8)
            else:
                toast('已朗读到全书结尾')
                self.stop_tts()
            return
        self._highlight_tts_para(self.tts_para)
        ok = self.tts.speak(self.para_texts[self.tts_para], 'p%d' % self.tts_para)
        if not ok:
            self.stop_tts()
            toast('朗读失败，语音引擎拒绝服务')

    def _on_tts_done(self, uid):
        if not self.reading:
            return
        self.tts_para += 1
        Clock.schedule_once(lambda dt: self._speak_current(), 0.15)

    def _highlight_tts_para(self, idx):
        if self.selected_para is not None and self.selected_para < len(self.para_widgets):
            self.para_widgets[self.selected_para].selected = False
        self.selected_para = idx
        if idx < len(self.para_widgets):
            self.para_widgets[idx].selected = True
            try:
                self.sv.scroll_to(self.para_widgets[idx], padding=dp(60))
            except Exception:
                pass

    def stop_tts(self):
        self.reading = False
        self.tts.stop()
        try:
            self.btn_read.text = '朗读'
            self.btn_read.background_color = (0.85, 0.45, 0.15, 1)
        except Exception:
            pass


# ============================================================
# App
# ============================================================
REQ_PICK_FILE = 0x1234
REQ_PICK_IMAGE = 0x1235


class NovelReaderApp(App):
    def build(self):
        self.title = '小说阅读器'
        self.library_path = os.path.join(self.user_data_dir, 'library.json')
        self.books_dir = os.path.join(self.user_data_dir, 'books')
        self.images_dir = os.path.join(self.user_data_dir, 'images')
        
        try:
            os.makedirs(self.books_dir, exist_ok=True)
            os.makedirs(self.images_dir, exist_ok=True)
        except Exception as e:
            print('mkdir error:', e)

        self._debug_log_path = os.path.join(self.user_data_dir, 'debug.log')
        try:
            open(self._debug_log_path, 'w').close()
        except Exception:
            pass
        self._log('=== app start ===')

        self._pending_cb = None
        self._pending_request = None
        self.library = self.load_library()

        self.sm = ScreenManager(transition=SlideTransition())
        self.library_screen = LibraryScreen(name='library')
        self.reader_screen = ReaderScreen(name='reader')
        self.sm.add_widget(self.library_screen)
        self.sm.add_widget(self.reader_screen)
        return self.sm

    def _log(self, msg):
        try:
            with open(self._debug_log_path, 'a', encoding='utf-8') as f:
                f.write('[%s] %s\n' % (time.strftime('%H:%M:%S'), msg))
        except Exception:
            pass
        print('[DEBUG]', msg)

    def on_start(self):
        self.library_screen.refresh()

    def on_pause(self):
        try:
            self.reader_screen.save_progress()
        except Exception:
            pass
        return True

    def on_stop(self):
        try:
            self.reader_screen.save_progress()
            self.reader_screen.tts.shutdown()
        except Exception:
            pass

    def load_library(self):
        try:
            with open(self.library_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return [Book(d) for d in data.get('books', [])]
        except Exception:
            return []

    def save_library(self):
        try:
            data = {'books': [b.to_dict() for b in self.library]}
            with open(self.library_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except Exception as e:
            print('save library error:', e)

    def delete_book(self, book):
        rs = self.reader_screen
        if rs.book is not None and rs.book.id == book.id:
            try:
                rs.stop_tts()
            except Exception:
                pass
            for attr in ('_save_ev', '_setting_save_ev'):
                ev = getattr(rs, attr, None)
                if ev is not None:
                    try:
                        ev.cancel()
                    except Exception:
                        pass
                    setattr(rs, attr, None)
            rs.book = None
            rs.book_text = ''
            rs.chapters = []
            rs.para_texts = []
            rs.para_widgets = []
            rs.selected_para = None
            rs.current_chapter = 0
            try:
                rs.content.clear_widgets()
                rs.lbl_chapter.text = ''
                rs._bg_img_rect.texture = None
                rs._bg_img_color.rgba = (1, 1, 1, 0)
                rs._bg_overlay_color.rgba = (0, 0, 0, 0)
            except Exception:
                pass
        if book.filename:
            try:
                p = os.path.join(self.user_data_dir, book.filename)
                if os.path.exists(p):
                    os.remove(p)
            except Exception as e:
                print('delete txt error:', e)
        if book.bg_image:
            try:
                p = os.path.join(self.user_data_dir, book.bg_image)
                if os.path.exists(p):
                    os.remove(p)
            except Exception as e:
                print('delete bg error:', e)
        self.library = [b for b in self.library if b.id != book.id]
        self.save_library()
        self.library_screen.refresh()
        toast('已删除《%s》' % book.title)

    def pick_file(self):
        self._log('pick_file clicked')
        if IS_ANDROID:
            self._pick_android('*/*', REQ_PICK_FILE, self._on_pick_txt)
        else:
            self._pick_desktop_txt()

    def pick_image(self):
        self._log('pick_image clicked')
        if IS_ANDROID:
            self._pick_android('image/*', REQ_PICK_IMAGE, self._on_pick_image)
        else:
            self._pick_desktop_image()

    def _pick_android(self, mime, req, cb):
        try:
            from android import activity
            Intent = autoclass('android.content.Intent')
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            intent = Intent(Intent.ACTION_GET_CONTENT)
            intent.setType(mime)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            self._pending_cb = cb
            self._pending_request = req
            self._log('pick_android: starting mime=%s req=%x' % (mime, req))
            try:
                activity.unbind(on_activity_result=self._on_activity_result)
            except Exception:
                pass
            activity.bind(on_activity_result=self._on_activity_result)
            PythonActivity.mActivity.startActivityForResult(intent, req)
            self._log('pick_android: startActivityForResult OK')
        except Exception as e:
            self._log('pick_android ERROR: %r' % e)
            toast('打开文件选择器失败: %s' % e)

    def _on_activity_result(self, requestCode, resultCode, intent):
        try:
            self._log('=== on_activity_result === req=%s res=%s intent=%s' % (
                requestCode, resultCode, intent is not None))
            uri_str = None
            if intent is not None:
                try:
                    uri = intent.getData()
                    if uri is None:
                        clip = intent.getClipData()
                        if clip is not None and clip.getItemCount() > 0:
                            uri = clip.getItemAt(0).getUri()
                    if uri is not None:
                        uri_str = str(uri.toString())
                except Exception as e:
                    self._log('extract uri error: %r' % e)
            self._log('uri_str=%s' % uri_str)

            pending_cb = getattr(self, '_pending_cb', None)
            self._pending_cb = None
            self._pending_request = None

            try:
                from android import activity
                activity.unbind(on_activity_result=self._on_activity_result)
            except Exception:
                pass

            if requestCode not in (REQ_PICK_FILE, REQ_PICK_IMAGE):
                self._log('unknown requestCode, ignore')
                return

            if uri_str is None:
                self._log('no uri (user canceled?)')
                Clock.schedule_once(lambda dt: toast('未选择文件'), 0)
                return

            Clock.schedule_once(
                lambda dt: self._do_pick_uri(pending_cb, uri_str), 0)
        except Exception as e:
            import traceback as tb
            self._log('on_activity_result ERROR:\n' + tb.format_exc())

    def _do_pick_uri(self, cb, uri_str):
        try:
            self._log('_do_pick_uri START uri=%s' % uri_str)
            Uri = autoclass('android.net.Uri')
            uri = Uri.parse(uri_str)
            name = self._query_name(uri) or 'novel.txt'
            self._log('_do_pick_uri name=%s' % name)
            data = self._read_uri(uri)
            self._log('_do_pick_uri read %d bytes' % len(data))
            if cb:
                cb(name, data)
                self._log('_do_pick_uri cb OK')
        except Exception as e:
            import traceback as tb
            self._log('_do_pick_uri ERROR:\n' + tb.format_exc())
            toast('读取文件失败: %s' % e)

    def _query_name(self, uri):
        try:
            resolver = mActivity.getContentResolver()
            cur = resolver.query(uri, None, None, None, None)
            if cur is None:
                self._log('query returned None cursor')
                return None
            try:
                idx = cur.getColumnIndex('_display_name')
                if idx >= 0 and cur.moveToFirst():
                    n = cur.getString(idx)
                    self._log('query name = %s' % n)
                    return n
                else:
                    self._log('query: no _display_name column')
                    return None
            finally:
                try:
                    cur.close()
                except Exception:
                    pass
        except Exception as e:
            self._log('query_name error: %r' % e)
            return None

    def _read_uri(self, uri):
        self._log('_read_uri using ParcelFileDescriptor method')
        resolver = mActivity.getContentResolver()
        pfd = resolver.openFileDescriptor(uri, "r")
        if not pfd:
            raise Exception('openFileDescriptor 返回 None，可能是无权限打开此文件')
        try:
            fd = pfd.detachFd()
            pfd.close()
            with os.fdopen(fd, 'rb') as f:
                data = f.read()
            self._log('_read_uri read %d bytes successfully' % len(data))
            return data
        except Exception as e:
            self._log('detachFd method ERROR: %r' % e)
            raise e

    def _pick_desktop_txt(self):
        try:
            from tkinter import Tk, filedialog
            root = Tk()
            root.withdraw()
            path = filedialog.askopenfilename(
                filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')])
            root.destroy()
            if path:
                with open(path, 'rb') as f:
                    data = f.read()
                self._on_pick_txt(os.path.basename(path), data)
        except Exception as e:
            toast('无法打开文件选择器: %s' % e)

    def _pick_desktop_image(self):
        try:
            from tkinter import Tk, filedialog
            root = Tk()
            root.withdraw()
            path = filedialog.askopenfilename(
                filetypes=[('图片', '*.jpg *.jpeg *.png *.bmp *.gif *.webp'),
                           ('所有文件', '*.*')])
            root.destroy()
            if path:
                with open(path, 'rb') as f:
                    data = f.read()
                self._on_pick_image(os.path.basename(path), data)
        except Exception as e:
            toast('无法打开图片选择器: %s' % e)

    def _on_pick_txt(self, filename, data):
        self._log('_on_pick_txt name=%s size=%d' % (filename, len(data)))
        self._import_book(data, filename)

    def _import_book(self, data, filename):
        try:
            self._log('_import_book START name=%s size=%d' % (filename, len(data)))
            
            bid = hashlib.md5(data).hexdigest()[:12]
            rel = 'books/%s.txt' % bid
            abs_path = os.path.join(self.user_data_dir, rel)
            
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, 'wb') as f:
                f.write(data)
                
            self._log('_import_book: saved to %s' % abs_path)

            text = decode_bytes(data)
            if not text.strip():
                self._log('_import_book: text is empty')
                toast('文件内容为空')
                return
                
            title = os.path.splitext(filename)[0] or '未命名'
            chapters = parse_chapters(text)
            self._log('_import_book: title=%s chapters=%d' % (title, len(chapters)))

            book = Book({
                'id': bid, 'title': title, 'filename': rel,
                'chapters': chapters,
                'progress': {'chapter': 0, 'scroll': 1.0},
                'theme': 'sepia', 'font_size': 18,
                'line_spacing': 1.2, 'bg_image': '',
            })
            self.library = [b for b in self.library if b.id != bid]
            self.library.insert(0, book)
            self.save_library()
            self.library_screen.refresh()
            self._log('_import_book: DONE, library size=%d' % len(self.library))
            toast('导入成功：《%s》共 %d 章' % (title, len(chapters)))
        except Exception as e:
            import traceback as tb
            err_str = tb.format_exc()
            self._log('_import_book ERROR:\n' + err_str)
            
            popup = Popup(title='导入失败', title_font=FONT_NAME, size_hint=(0.95, 0.7))
            box = BoxLayout(orientation='vertical', spacing=dp(4), padding=dp(6))
            lbl = L(text=err_str, halign='left', valign='top', size_hint_y=None, font_size=sp(12))
            lbl.bind(texture_size=lambda *a: setattr(lbl, 'height', lbl.texture_size[1]))
            lbl.text_size = (Window.width * 0.85, None)
            sv = ScrollView()
            sv.add_widget(lbl)
            box.add_widget(sv)
            box.add_widget(B(text='关闭', size_hint_y=None, height=dp(44),
                             on_release=lambda *a: popup.dismiss()))
            popup.content = box
            popup.open()

    def _on_pick_image(self, filename, data):
        self._log('_on_pick_image name=%s size=%d' % (filename, len(data)))
        self._import_bg_image(data, filename)

    def _import_bg_image(self, data, filename):
        try:
            if not self.reader_screen.book:
                toast('请先打开一本书再设置图片背景')
                return
            ext = (os.path.splitext(filename)[1] or '.jpg').lower()
            if ext not in ('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp'):
                ext = '.jpg'
            rel = 'images/%s_bg%s' % (self.reader_screen.book.id, ext)
            abs_path = os.path.join(self.user_data_dir, rel)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, 'wb') as f:
                f.write(data)
            old = self.reader_screen.book.bg_image
            if old and old != rel:
                try:
                    op = os.path.join(self.user_data_dir, old)
                    if os.path.exists(op):
                        os.remove(op)
                except Exception:
                    pass
            self.reader_screen.set_bg_image(rel)
            toast('背景图片已应用')
        except Exception as e:
            self._log('_import_bg_image ERROR: %r' % e)
            toast('设置背景失败: %s' % e)


# ============================================================
# 入口
# ============================================================
if __name__ == '__main__':
    try:
        NovelReaderApp().run()
    except Exception:
        tb = traceback.format_exc()
        print('\n\n========== 出错啦 ==========')
        print(tb)
        print('============================\n')
        try:
            with open('error.log', 'w', encoding='utf-8', errors='replace') as f:
                f.write(tb)
        except Exception:
            pass
        try:
            input('按回车键退出...')
        except Exception:
            pass
