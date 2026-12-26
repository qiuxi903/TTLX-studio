from enum import IntFlag

import comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 as __wrapper_module__
from comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0 import (
    OLE_ENABLEDEFAULTBOOL, Checked, OLE_XPOS_HIMETRIC, Picture,
    OLE_OPTEXCLUSIVE, Monochrome, DISPMETHOD, OLE_XSIZE_CONTAINER,
    OLE_XSIZE_PIXELS, Gray, IUnknown, FONTNAME, FONTBOLD,
    IEnumVARIANT, OLE_YSIZE_CONTAINER, Color, FONTSIZE, Default,
    IDispatch, IFontEventsDisp, OLE_YPOS_CONTAINER, Unchecked, BSTR,
    OLE_HANDLE, OLE_XSIZE_HIMETRIC, IFont, HRESULT, FontEvents,
    DISPPARAMS, typelib_path, StdFont, OLE_XPOS_PIXELS, IPicture,
    OLE_YPOS_PIXELS, FONTSTRIKETHROUGH, FONTUNDERSCORE, FONTITALIC,
    IPictureDisp, VgaColor, StdPicture, Library, IFontDisp, dispid,
    DISPPROPERTY, OLE_CANCELBOOL, EXCEPINFO, OLE_YSIZE_PIXELS,
    VARIANT_BOOL, OLE_YPOS_HIMETRIC, _lcid, COMMETHOD, CoClass,
    OLE_YSIZE_HIMETRIC, OLE_COLOR, GUID, OLE_XPOS_CONTAINER,
    _check_version, Font
)


class OLE_TRISTATE(IntFlag):
    Unchecked = 0
    Checked = 1
    Gray = 2


class LoadPictureConstants(IntFlag):
    Default = 0
    Monochrome = 1
    VgaColor = 2
    Color = 4


__all__ = [
    'OLE_ENABLEDEFAULTBOOL', 'typelib_path', 'StdFont',
    'OLE_XPOS_PIXELS', 'IPicture', 'OLE_YPOS_PIXELS', 'Checked',
    'FONTSTRIKETHROUGH', 'OLE_XPOS_HIMETRIC', 'Picture',
    'OLE_OPTEXCLUSIVE', 'OLE_TRISTATE', 'Monochrome',
    'OLE_XSIZE_CONTAINER', 'OLE_XSIZE_PIXELS', 'Gray',
    'FONTUNDERSCORE', 'FONTNAME', 'FONTBOLD', 'FONTITALIC',
    'IPictureDisp', 'OLE_YSIZE_CONTAINER', 'VgaColor', 'Color',
    'StdPicture', 'FONTSIZE', 'Library', 'IFontDisp', 'Default',
    'OLE_CANCELBOOL', 'IFontEventsDisp', 'OLE_YSIZE_PIXELS',
    'OLE_YPOS_CONTAINER', 'Unchecked', 'OLE_YPOS_HIMETRIC',
    'OLE_HANDLE', 'OLE_XSIZE_HIMETRIC', 'OLE_YSIZE_HIMETRIC', 'IFont',
    'LoadPictureConstants', 'OLE_COLOR', 'OLE_XPOS_CONTAINER',
    'FontEvents', 'Font'
]

