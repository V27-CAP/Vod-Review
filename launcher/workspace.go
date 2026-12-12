package main

import (
	"fmt"
	"math"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
)

func fill(c *walk.Canvas, color walk.Color, r walk.Rectangle) {
	if r.Width <= 0 || r.Height <= 0 {
		return
	}
	b, err := walk.NewSolidColorBrush(color)
	if err != nil {
		return
	}
	defer b.Dispose()
	c.FillRectangle(b, r)
}
func brandMark(p palette) Widget {
	var mark *walk.CustomWidget
	return CustomWidget{AssignTo: &mark, Alignment: AlignHNearVCenter, MinSize: Size{Width: 34, Height: 34}, MaxSize: Size{Width: 34, Height: 34}, PaintMode: PaintBuffered, Paint: func(c *walk.Canvas, r walk.Rectangle) error {
		fill(c, p.base, r)
		bounds := mark.ClientBounds()
		y := (bounds.Height - 34) / 2
		fill(c, p.accent, walk.Rectangle{X: 0, Y: y, Width: 34, Height: 34})
		for i, h := range []int{9, 18, 12, 21} {
			fill(c, p.onAccent, walk.Rectangle{X: 7 + i*6, Y: y + (34-h)/2, Width: 3, Height: h})
		}
		return nil
	}}
}

// A compact waveform with cut handles also fits the minimum window size.
func importMark(p palette) Widget {
	var mark *walk.CustomWidget
	return CustomWidget{AssignTo: &mark, PaintMode: PaintBuffered, InvalidatesOnResize: true, MinSize: Size{Height: 74}, MaxSize: Size{Height: 74}, Paint: func(c *walk.Canvas, _ walk.Rectangle) error {
		r := mark.ClientBounds()
		fill(c, p.panel, r)
		x, y := r.Width/2, r.Height/2
		heights := []int{4, 10, 6, 20, 12, 30, 22, 8, 16, 28, 10, 6, 24, 44, 20, 30, 56, 38, 16, 26, 10, 18, 48, 22, 36, 14, 6, 20, 12, 32, 16, 8, 12, 4, 8}
		for i, h := range heights {
			dx := (i - len(heights)/2) * 8
			col := p.edge
			if dx >= -40 && dx <= 40 {
				col = p.accent
			}
			fill(c, col, walk.Rectangle{X: x + dx - 2, Y: y - h/2, Width: 4, Height: h})
		}
		for _, dx := range []int{-48, 48} {
			fill(c, p.accent, walk.Rectangle{X: x + dx - 1, Y: y - 32, Width: 2, Height: 64})
			for _, dy := range []int{-33, 30} {
				fill(c, p.accent, walk.Rectangle{X: x + dx - 4, Y: y + dy, Width: 8, Height: 3})
			}
		}
		return nil
	}}
}

func (u *desk) welcomePanel() Composite {
	p, t := u.colors(), u.t
	return Composite{AssignTo: &u.welcome, Background: solid(p.panel), Layout: VBox{Margins: Margins{Left: 18, Top: 10, Right: 18, Bottom: 10}, Spacing: 12}, Children: []Widget{
		VSpacer{}, importMark(p),
		TextLabel{Text: t("Encontre os destaques da live", "Find highlights in your stream"), TextAlignment: AlignHCenterVCenter, Font: display(23), TextColor: p.ink},
		TextLabel{Text: t("Arraste um vídeo MP4, MKV ou MOV para cá.", "Drop an MP4, MKV or MOV video here."), TextAlignment: AlignHCenterVCenter, TextColor: p.muted},
		Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{HSpacer{}, PushButton{Name: "primary", AssignTo: &u.welcomeLoad, Text: t("Escolher vídeo…", "Choose video…"), MinSize: Size{Width: 174, Height: 40}, OnClicked: u.pickVideo}, HSpacer{}}},
		VSpacer{},
	}}
}

func (u *desk) statusColor(status string) walk.Color {
	light := u.Theme == "light"
	switch status {
	case "approved":
		if light {
			return walk.RGB(28, 138, 72)
		}
		return walk.RGB(56, 204, 118)
	case "rejected":
		if light {
			return walk.RGB(192, 57, 43)
		}
		return walk.RGB(235, 87, 87)
	default:
		if light {
			return walk.RGB(183, 132, 10)
		}
		return walk.RGB(242, 196, 56)
	}
}

type clipRows struct{ u *desk }

func (s clipRows) ItemHeightDependsOnWidth() bool  { return false }
func (s clipRows) DefaultItemHeight() int          { return walk.IntFrom96DPI(70, s.u.queue.DPI()) }
func (s clipRows) ItemHeight(index, width int) int { return s.DefaultItemHeight() }
func (s clipRows) StyleItem(st *walk.ListItemStyle) {
	u := s.u
	i := st.Index()
	c := st.Canvas()
	if i < 0 || i >= len(u.visible) || c == nil {
		return
	}
	clip := u.project.Clips[u.visible[i]]
	p := u.colors()
	r := st.Bounds()
	selected := u.queue.CurrentIndex() == i
	fill(c, p.base, r)
	bg, border := p.panel, p.raised
	if selected {
		bg, border = p.raised, p.accent
		if u.Theme == "red" {
			bg = rgb(0x3a1c24)
		}
	}
	card := walk.Rectangle{X: r.X, Y: r.Y + 3, Width: r.Width, Height: r.Height - 6}
	fill(c, border, card)
	fill(c, bg, walk.Rectangle{X: card.X + 1, Y: card.Y + 1, Width: card.Width - 2, Height: card.Height - 2})
	if selected {
		fill(c, p.accent, walk.Rectangle{X: card.X, Y: card.Y, Width: 4, Height: card.Height})
	}
	flags := walk.TextSingleLine | walk.TextEndEllipsis | walk.TextNoPrefix | walk.TextVCenter
	fill(c, u.statusColor(clip.Status), walk.Rectangle{X: r.X + 14, Y: r.Y + 18, Width: 8, Height: 8})
	c.DrawText(clip.Name, u.queue.Font(), p.ink, walk.Rectangle{X: r.X + 30, Y: r.Y + 9, Width: r.Width - 38, Height: 25}, flags)
	state := u.t("Pendente", "Pending")
	if clip.Status == "approved" {
		state = u.t("Aprovado", "Approved")
	} else if clip.Status == "rejected" {
		state = u.t("Rejeitado", "Rejected")
	}
	label := fmt.Sprintf("%s   /   %s   /   %s", clock(clip.Start), formatClipDuration(clip.End-clip.Start), state)
	c.DrawText(label, u.queueSummary.Font(), p.muted, walk.Rectangle{X: r.X + 30, Y: r.Y + 34, Width: r.Width - 38, Height: 22}, flags)
}

// The time scale follows the source even when the queue is sorted by score.
func (u *desk) highlightTrack() Widget {
	p := u.colors()
	return CustomWidget{
		AssignTo: &u.overview, Font: font(9, false), PaintMode: PaintBuffered, InvalidatesOnResize: true,
		MinSize: Size{Height: 50}, MaxSize: Size{Height: 50},
		ToolTipText: u.t("Clique para selecionar o destaque mais próximo na VOD.", "Click to select the nearest highlight in the VOD."),
		OnMouseDown: func(x, y int, button walk.MouseButton) {
			if button != walk.LeftButton || u.busy || u.restoring || len(u.visible) == 0 {
				return
			}
			width := u.overview.ClientBoundsPixels().Width
			if width <= 0 {
				return
			}
			at := float64(x) * u.project.Meta.Duration / float64(width)
			nearest, best := 0, math.Inf(1)
			for i, idx := range u.visible {
				distance := math.Abs(u.project.Clips[idx].Peak - at)
				if distance < best {
					nearest, best = i, distance
				}
			}
			u.queue.SetCurrentIndex(nearest)
		},
		Paint: func(c *walk.Canvas, _ walk.Rectangle) error {
			r := u.overview.ClientBounds()
			fill(c, p.panel, r)
			dur := u.project.Meta.Duration
			if dur <= 0 || r.Width < 1 {
				return nil
			}
			fill(c, p.base, walk.Rectangle{Y: 24, Width: r.Width, Height: 24})
			divisions := 4
			if r.Width >= 720 {
				divisions = 6
			}
			if r.Width >= 1000 {
				divisions = 8
			}
			for i := 0; i <= divisions; i++ {
				x := i * (r.Width - 1) / divisions
				align := walk.TextSingleLine | walk.TextCenter
				left := x - 45
				if i == 0 {
					left = 0
					align = walk.TextSingleLine
				}
				if i == divisions {
					left = r.Width - 90
					align = walk.TextSingleLine | walk.TextRight
				}
				c.DrawText(clock(dur*float64(i)/float64(divisions)), u.overview.Font(), p.muted, walk.Rectangle{X: left, Width: 90, Height: 17}, align)
				fill(c, p.edge, walk.Rectangle{X: x, Y: 17, Width: 1, Height: 7})
			}
			draw := func(clip Clip, selected bool) {
				x := min(r.Width-5, int(clip.Start/dur*float64(r.Width)))
				w := max(5, int((clip.End-clip.Start)/dur*float64(r.Width)))
				col := p.edge
				if selected {
					col = p.accent
					peak := int(clip.Peak / dur * float64(r.Width))
					fill(c, col, walk.Rectangle{X: peak, Y: 17, Width: 2, Height: 33})
				}
				fill(c, col, walk.Rectangle{X: x, Y: 27, Width: w, Height: 18})
			}
			for _, idx := range u.visible {
				draw(u.project.Clips[idx], false)
			}
			if clip := u.clip(); clip != nil {
				current := *clip
				current.Start, current.End = u.start.Value(), u.end.Value()
				draw(current, true)
			}
			return nil
		},
	}
}

// Client width in device-independent pixels required for both review panes.
const compactReviewWidth = 960
const queueWidth = 348

func (u *desk) arrangeReview() {
	review := u.project.Project != ""
	list := u.listOpen || u.clip() == nil
	width := queueWidth
	if u.compact {
		width = 0
	}
	if u.queuePane.MaxSize().Width != width {
		u.queuePane.SetMinMaxSize(walk.Size{Width: queueWidth}, walk.Size{Width: width})
	}
	u.wordmark.SetVisible(!review || !u.compact)
	u.queuePane.SetVisible(!u.compact || list)
	u.editorPane.SetVisible(!u.compact || !list)
	u.file.SetVisible(review && !u.compact)
	u.paneSwitch.SetVisible(review && u.compact && !u.shorts.active)
	if u.shorts.active {
		u.shorts.arrange()
	}
	u.paneSwitch.SetEnabled(u.clip() != nil && !u.busy && !u.restoring)
	if list {
		u.paneSwitch.SetText(u.t("Abrir corte selecionado", "Open selected clip"))
	} else {
		u.paneSwitch.SetText(u.t("Ver lista de destaques", "Show highlight list"))
	}
}
