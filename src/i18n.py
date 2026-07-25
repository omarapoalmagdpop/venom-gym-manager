import json
import os
import threading
from database import get_setting, set_setting

# Lock for thread safety
_lock = threading.Lock()

_locales = {}
_current_lang = "ar"
_default_lang = "ar"
_locales_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales")

def _load_locales():
    global _locales
    if not os.path.exists(_locales_dir):
        os.makedirs(_locales_dir, exist_ok=True)
    
    for filename in os.listdir(_locales_dir):
        if filename.endswith(".json"):
            lang_code = filename[:-5]
            try:
                with open(os.path.join(_locales_dir, filename), "r", encoding="utf-8") as f:
                    _locales[lang_code] = json.load(f)
            except Exception as e:
                print(f"Error loading locale {lang_code}: {e}")

def _get_nested_value(d, keys):
    for key in keys:
        if isinstance(d, dict) and key in d:
            d = d[key]
        else:
            return None
    return d

def init_i18n():
    global _current_lang
    with _lock:
        _load_locales()
        try:
            # Try to get from database
            saved_lang = get_setting("language", default="")
            if saved_lang and saved_lang in _locales:
                _current_lang = saved_lang
            else:
                _current_lang = _default_lang
        except Exception as e:
            print(f"Error reading language from DB: {e}")
            _current_lang = _default_lang

def set_language(lang_code):
    global _current_lang
    with _lock:
        if lang_code in _locales:
            _current_lang = lang_code
            try:
                set_setting("language", lang_code)
            except Exception as e:
                print(f"Error saving language to DB: {e}")
            return True
        return False

def get_language():
    with _lock:
        return _current_lang

def get_available_languages():
    with _lock:
        return list(_locales.keys())

def t(key, **kwargs):
    with _lock:
        lang = _current_lang
        
    keys = key.split(".")
    
    # Try current language
    lang_dict = _locales.get(lang, {})
    val = _get_nested_value(lang_dict, keys)
    
    # Try default language if not found
    if val is None and lang != _default_lang:
        default_dict = _locales.get(_default_lang, {})
        val = _get_nested_value(default_dict, keys)
    
    if val is None:
        return key  # Fallback to the key itself
    
    if kwargs and isinstance(val, str):
        try:
            return val.format(**kwargs)
        except KeyError:
            return val # If format fails, return unformatted
            
    return val

# Initialize on import
init_i18n()
