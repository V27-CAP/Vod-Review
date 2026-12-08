package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"image/jpeg"
	"math"
	"strconv"
	"strings"
	"syscall"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
	"golang.org/x/sys/windows"
)

type frameRequest struct {
	Seconds float64 `json:"seconds"`
	Mode    string  `json:"mode"`
	Anchor  *int64  `json:"anchor,omitempty"`
	serial  int
}

type sourceFrame struct {
	PTS          int64
	Seconds, End float64
	Image        []byte
	Error        string
}

// The decoder stays open for this explorer session. Only the latest pending
// cursor position is queued, even when reading a long GOP from a slow drive.
func readSourceFrames(ctx context.Context, project Review, requests <-chan frameRequest, display func(frameRequest, sourceFrame)) error {
	dir, err := install(ctx, func(string, int) {})
	if err != nil {
		return err
	}
	cmd := interpreter(dir, "-u", "-m", "vodcut.scrub", project.Meta.Path, project.Project, strconv.Itoa(project.Meta.VideoIndex))
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	input, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	defer output.Close()
	var diagnostic bytes.Buffer
	cmd.Stderr = &diagnostic
	if err = cmd.Start(); err != nil {
		return err
	}
	stop := context.AfterFunc(ctx, func() { _ = cmd.Process.Kill() })
	defer stop()
	defer func() { _ = input.Close(); _ = cmd.Process.Kill(); _ = cmd.Wait() }()
	enc, dec := json.NewEncoder(input), json.NewDecoder(output)
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case req := <-requests:
			if err = enc.Encode(req); err != nil {
				return err
			}
			var result sourceFrame
			if err = dec.Decode(&result); err != nil {
				_ = input.Close()
				_ = cmd.Wait()
				if message := strings.TrimSpace(diagnostic.String()); message != "" {
					return fmt.Errorf("%s", message)
				}
				return err
			}
			display(req, result)
		}
	}
}

func frameClock(seconds float64) string {
	ms := int(math.Round(math.Max(0, seconds) * 1000))
	return fmt.Sprintf("%02d:%02d:%02d.%03d", ms/3600000, ms/60000%60, ms/1000%60, ms%1000)
}

func (u *desk) exploreVOD() {
	if u.scrubbing {
		u.stopPreview()
		return
	}
	clip := u.clip()
	if clip == nil || u.busy {
		return
	}
	u.stopPreview()
	project := u.project
	duration := project.Meta.Duration
	ctx, cancel := context.WithCancel(context.Background())
	requests := make(chan frameRequest, 1)
	var panel *walk.Composite
	var screen *walk.ImageView
	var line *walk.Label
	var slider *walk.Slider
	var prev, next, markIn, markOut, zoom *walk.PushButton
	var bitmap *walk.Bitmap
	var shown sourceFrame
	var serial int
	var syncing, dragging, zoomed, ready bool
	lo, hi := 0.0, duration
	cursor := clip.Peak
	enableMarks := func(exact bool) {
		ready = exact
		prev.SetEnabled(exact)
		next.SetEnabled(exact)
		markIn.SetEnabled(exact && shown.Seconds <= clip.Peak && shown.Seconds < u.end.Value())
		markOut.SetEnabled(exact && shown.End > clip.Peak && shown.End > u.start.Value())
	}
	request := func(pos float64, mode string) {
		cursor = math.Max(0, math.Min(duration, pos))
		serial++
		r := frameRequest{Seconds: cursor, Mode: mode, serial: serial}
		if mode == "prev" || mode == "next" {
			p := shown.PTS
			r.Anchor = &p
		}
		enableMarks(false)
		line.SetText(u.t("Buscando ", "Seeking ") + frameClock(cursor))
		select {
		case <-requests:
		default:
		}
		requests <- r
	}
	setSlider := func(pos float64) {
		syncing = true
		slider.SetRange(0, maxInt(1, int(math.Ceil((hi-lo)*1000))))
		slider.SetValue(int(math.Round((pos - lo) * 1000)))
		syncing = false
	}
	step := func(mode string) {
		if ready {
			request(shown.Seconds, mode)
		}
	}
	view := Composite{AssignTo: &panel, Layout: VBox{MarginsZero: true, Spacing: 4}, Children: []Widget{
		ImageView{AssignTo: &screen, Mode: ImageViewModeZoom, Background: solid(walk.RGB(24, 24, 26)), StretchFactor: 8, MinSize: Size{Height: 125}},
		Label{AssignTo: &line, NoPrefix: true, EllipsisMode: EllipsisEnd},
		Slider{AssignTo: &slider, Tracking: true, MaxValue: 1, OnValueChanged: func() {
			if syncing || markOut == nil || !u.scrubbing {
				return
			}
			mode := "exact"
			if dragging {
				mode = "fast"
			}
			request(lo+float64(slider.Value())/1000, mode)
		}},
		Composite{Layout: Flow{MarginsZero: true, Spacing: 5}, Children: []Widget{
			PushButton{AssignTo: &prev, Text: u.t("−1 quadro", "−1 frame"), OnClicked: func() { step("prev") }},
			PushButton{AssignTo: &next, Text: u.t("+1 quadro", "+1 frame"), OnClicked: func() { step("next") }},
			PushButton{AssignTo: &zoom, Text: u.t("Ampliar trecho", "Zoom in"), OnClicked: func() {
				zoomed = !zoomed
				lo, hi = 0, duration
				if zoomed {
					lo = math.Max(0, cursor-15)
					hi = math.Min(duration, lo+30)
					lo = math.Max(0, hi-30)
					zoom.SetText(u.t("VOD inteira", "Full VOD"))
				} else {
					zoom.SetText(u.t("Ampliar trecho", "Zoom in"))
				}
				setSlider(cursor)
			}},
			PushButton{Text: u.t("Ir ao pico", "Jump to peak"), OnClicked: func() {
				lo, hi = 0, duration
				zoomed = false
				zoom.SetText(u.t("Ampliar trecho", "Zoom in"))
				setSlider(clip.Peak)
				request(clip.Peak, "exact")
			}},
			PushButton{AssignTo: &markIn, Text: u.t("Iniciar neste quadro", "Start at frame"), OnClicked: func() {
				if ready {
					_ = u.start.SetValue(math.Max(0, math.Floor(shown.Seconds*1000+1e-8)/1000))
					u.refreshInterval()
					u.status.SetText(u.t("Início marcado. Aprove o corte para salvar.", "Start marked. Approve the clip to save."))
				}
			}},
			PushButton{AssignTo: &markOut, Text: u.t("Terminar neste quadro", "End after frame"), OnClicked: func() {
				if ready {
					_ = u.end.SetValue(math.Min(duration, math.Floor(shown.End*1000+1e-8)/1000))
					u.refreshInterval()
					u.status.SetText(u.t("Fim marcado. Aprove o corte para salvar.", "End marked. Approve the clip to save."))
				}
			}},
		}},
	}}
	items := []Widget{view}
	u.skin(items, u.colors().panel, nil)
	if err := items[0].Create(NewBuilder(u.previewHost)); err != nil {
		cancel()
		u.error(err)
		return
	}
	bindTimeline(slider, func(active bool) { dragging = active })
	u.scrubbing = true
	u.previewCancel = func() {
		cancel()
		screen.SetImage(nil)
		if bitmap != nil {
			bitmap.Dispose()
		}
		panel.Dispose()
		u.scrubbing = false
		u.explore.SetText(u.t("Explorar VOD", "Explore VOD"))
	}
	u.explore.SetText(u.t("Fechar exploração", "Close explorer"))
	u.image.SetVisible(false)
	u.previewHost.SetVisible(true)
	setSlider(cursor)
	request(cursor, "exact")
	window := u.mw
	go func() {
		err := readSourceFrames(ctx, project, requests, func(req frameRequest, result sourceFrame) {
			img, imgErr := jpeg.Decode(bytes.NewReader(result.Image))
			window.Synchronize(func() {
				if ctx.Err() != nil || (req.serial != serial && !(dragging && req.Mode == "fast")) {
					return
				}
				if result.Error != "" || imgErr != nil {
					line.SetText(u.t("Falha ao ler o quadro. ", "Could not read frame. ") + result.Error)
					return
				}
				b, err := walk.NewBitmapFromImageForDPI(img, 96)
				if err != nil {
					line.SetText(err.Error())
					return
				}
				old := bitmap
				bitmap = b
				screen.SetImage(b)
				if old != nil {
					old.Dispose()
				}
				shown = result
				exact := req.Mode != "fast" && req.serial == serial
				if exact {
					cursor = math.Max(0, math.Min(duration, shown.Seconds))
					if zoomed && (cursor < lo || cursor > hi) {
						lo = math.Max(0, cursor-15)
						hi = math.Min(duration, lo+30)
					}
					setSlider(cursor)
					line.SetText(u.t("Quadro da VOD  ", "Source frame  ") + frameClock(cursor))
				} else {
					line.SetText(u.t("Cursor  ", "Cursor  ") + frameClock(cursor) + u.t("   ·   Miniatura  ", "   ·   Thumbnail  ") + frameClock(shown.Seconds))
				}
				enableMarks(exact)
			})
		})
		if err != nil && ctx.Err() == nil {
			window.Synchronize(func() {
				if ctx.Err() == nil {
					u.stopPreview()
					u.error(err)
				}
			})
		}
	}()
}
