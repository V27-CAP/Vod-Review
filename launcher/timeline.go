package main

import (
	"math"
	"syscall"
	"unsafe"

	"github.com/lxn/walk"
	"github.com/lxn/win"
)

// A native trackbar normally pages when the user clicks away from its thumb.
// Timeline clicks and drags instead refer to absolute positions along the track.
type timelineInput struct {
	slider   *walk.Slider
	drag     func(bool)
	captured bool
}

var timelines = map[win.HWND]*timelineInput{}
var timelineProc uintptr

func bindTimeline(s *walk.Slider, drag func(bool)) {
	if timelineProc == 0 {
		timelineProc = syscall.NewCallback(timelineMessage)
	}
	if ok, _, _ := setSubclass.Call(uintptr(s.Handle()), timelineProc, 2, 0); ok != 0 {
		timelines[s.Handle()] = &timelineInput{slider: s, drag: drag}
	}
}
func timelineMessage(h win.HWND, msg uint32, wp, lp, id, data uintptr) uintptr {
	t := timelines[h]
	if t != nil {
		switch msg {
		case win.WM_LBUTTONDOWN, win.WM_LBUTTONDBLCLK, win.WM_MOUSEMOVE, win.WM_LBUTTONUP:
			if msg == win.WM_LBUTTONDOWN || msg == win.WM_LBUTTONDBLCLK {
				win.SetFocus(h)
				win.SetCapture(h)
				t.captured = true
				t.drag(true)
			}
			if t.captured {
				var channel, thumb win.RECT
				// TBM_GETCHANNELRECT and TBM_GETTHUMBRECT use client pixels.
				win.SendMessage(h, win.WM_USER+26, 0, uintptr(unsafe.Pointer(&channel)))
				win.SendMessage(h, win.WM_USER+25, 0, uintptr(unsafe.Pointer(&thumb)))
				half := (thumb.Right - thumb.Left) / 2
				left, right := channel.Left+half, channel.Right-half-1
				if msg == win.WM_LBUTTONUP {
					t.captured = false
					t.drag(false)
					win.ReleaseCapture()
				}
				if right > left {
					x := int32(int16(lp))
					f := math.Min(1, math.Max(0, float64(x-left)/float64(right-left)))
					t.slider.SetValue(t.slider.MinValue() + int(math.Round(f*float64(t.slider.MaxValue()-t.slider.MinValue()))))
				}
				return 0
			}
		case win.WM_CAPTURECHANGED:
			if t.captured {
				t.captured = false
				t.drag(false)
				t.slider.SetValue(t.slider.Value())
			}
		case win.WM_NCDESTROY:
			delete(timelines, h)
			removeSubclass.Call(uintptr(h), timelineProc, id)
		}
	}
	result, _, _ := nextSubclass.Call(uintptr(h), uintptr(msg), wp, lp)
	return result
}
