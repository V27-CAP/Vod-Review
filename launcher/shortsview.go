package main

import (
	"fmt"
	"path/filepath"
	"slices"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
)

func (s *shortsDesk) view() Widget {
	t, p := s.u.t, s.u.colors()
	row := func(children ...Widget) Composite {
		return Composite{Layout: HBox{MarginsZero: true, Spacing: 6}, Children: children}
	}
	title := func(text string) Label { return Label{Text: text, Font: display(14), TextColor: p.ink} }
	note := func(text string) Label { return Label{Text: text, Font: font(10, true), TextColor: p.muted} }
	slider := func(ptr **walk.Slider, low, high, val int, fn func()) Slider {
		return Slider{AssignTo: ptr, MinValue: low, MaxValue: high, Value: val, Tracking: true, OnValueChanged: fn, MaxSize: Size{Height: 25}}
	}
	page := func(i int, name string) PushButton {
		return PushButton{Name: "subTab", AssignTo: &s.pages[i], Text: name, OnClicked: func() { s.page = i; s.arrange() }}
	}
	tab := func(i int, name string) PushButton {
		return PushButton{Name: "subTab", AssignTo: &s.tabs[i], Text: name, OnClicked: func() { s.section(i) }}
	}
	sortBy := func(timeOrder bool) {
		id := ""
		if s.ready() {
			id = s.items[s.index].ID
		}
		s.chronological = timeOrder
		s.refresh(id)
	}
	column := func(ptr **walk.Composite, children ...Widget) Composite {
		return Composite{AssignTo: ptr, Layout: VBox{MarginsZero: true, Spacing: 7}, Children: children}
	}
	timeField := func(name string, ptr **walk.NumberEdit) Composite {
		return column(nil, note(name), NumberEdit{AssignTo: ptr, MinValue: 0, MaxValue: 9999999, Decimals: 3, Increment: 0.1, OnValueChanged: s.change})
	}
	left := ScrollView{AssignTo: &s.left, MinSize: Size{Width: 270}, MaxSize: Size{Width: 300}, Background: solid(p.base), Layout: Grid{Columns: 1, MarginsZero: true}, Children: []Widget{
		Composite{Layout: VBox{Margins: Margins{Left: 16, Top: 12, Right: 16, Bottom: 10}, Spacing: 7}, Children: []Widget{
			row(title("SHORTS"), HSpacer{}, Label{AssignTo: &s.summary, Font: display(11), TextColor: p.accent}),
			row(note(t("Quantidade", "Number of Shorts")), HSpacer{}, Label{AssignTo: &s.quantity, Font: font(10, true)}),
			slider(&s.count, 1, 10, 5, s.labels),
			row(note(t("Duração por Short", "Length per Short")), HSpacer{}, Label{AssignTo: &s.duration, Font: font(10, true)}),
			slider(&s.length, 0, 36, 0, s.labels),
			PushButton{AssignTo: &s.generateBtn, Name: "primary", Text: t("Gerar Shorts", "Generate Shorts"), MinSize: Size{Height: 35}, OnClicked: s.generate},
			PushButton{AssignTo: &s.random, Text: t("+  Adicionar aleatório", "+  Add random Short"), OnClicked: s.addRandom},
			row(PushButton{Name: "subTab", AssignTo: &s.score, Text: t("PONTUAÇÃO", "TOP SCORE"), OnClicked: func() { sortBy(false) }},
				PushButton{Name: "subTab", AssignTo: &s.order, Text: t("CRONOLOGIA", "BY TIME"), OnClicked: func() { sortBy(true) }}),
			ListBox{AssignTo: &s.queue, ItemStyler: shortRows{s}, Model: []string{}, Font: font(10, true), StretchFactor: 10, MinSize: Size{Width: 212, Height: 135}, OnCurrentIndexChanged: s.choose, OnItemActivated: func() { s.page = 1; s.arrange() }},
		}},
	}}
	monitor := Composite{AssignTo: &s.monitor, StretchFactor: 4, MinSize: Size{Width: 268}, Background: solid(p.panel), Layout: VBox{Margins: Margins{Left: 12, Top: 12, Right: 12, Bottom: 10}, Spacing: 6}, Children: []Widget{
		row(Label{Text: "9:16", TextColor: p.accent, Font: display(12)}, Label{AssignTo: &s.heading, Font: font(10, true), EllipsisMode: EllipsisEnd, NoPrefix: true, StretchFactor: 2}),
		ImageView{AssignTo: &s.image, Mode: ImageViewModeZoom, Background: solid(rgb(0x09090b)), MinSize: Size{Height: 80}, StretchFactor: 12},
		Composite{AssignTo: &s.host, Visible: false, StretchFactor: 12, Layout: VBox{MarginsZero: true}},
		slider(&s.seek, 0, 1000, 0, s.change),
		row(PushButton{Name: "primary", AssignTo: &s.play, Text: t("Reproduzir", "Play"), MinSize: Size{Height: 34}, OnClicked: func() {
			if s.u.previewCancel != nil {
				s.stop()
				s.u.status.SetText("")
				return
			}
			if s.ready() {
				s.render(true)
			}
		}}, HSpacer{}, Label{AssignTo: &s.interval, Font: font(10, true), TextColor: p.muted}),
		CheckBox{AssignTo: &s.guides, Checked: true, Text: t("Mostrar áreas de risco", "Show safe zone guides"), OnClicked: s.change},
	}}
	camera := column(&s.panels[0],
		title(t("Enquadramento", "Framing")),
		ComboBox{AssignTo: &s.layout, Model: []string{t("Preencher tela", "Fill screen"), t("Vídeo inteiro", "Fit video"), t("Tela dividida", "Split screen"), t("Câmera circular", "Circle camera"), t("Câmera quadrada", "Box camera")}, CurrentIndex: 0, OnCurrentIndexChanged: s.change},
		PushButton{Text: t("Marcar câmera no vídeo…", "Select camera in video…"), OnClicked: s.chooseCam},
		column(&s.cameraOptions, CheckBox{AssignTo: &s.bottom, Text: t("Câmera embaixo", "Camera at bottom"), OnClicked: s.change},
			note(t("Tamanho da câmera", "Camera size")), slider(&s.size, 15, 50, 30, s.change)),
		column(&s.position, note("Zoom"), slider(&s.zoom, 100, 200, 100, s.change),
			note(t("Esquerda   /   Direita", "Left   /   Right")), slider(&s.x, 0, 100, 50, s.change),
			note(t("Acima   /   Abaixo", "Up   /   Down")), slider(&s.y, 0, 100, 50, s.change)),
	)
	edit := column(&s.panels[1], title(t("Recorte na VOD", "Trim in VOD")),
		s.trimTrack(),
		row(PushButton{Text: t("Iniciar aqui", "Start here"), OnClicked: func() { s.trimHere(true) }},
			PushButton{Text: t("Terminar aqui", "End here"), OnClicked: func() { s.trimHere(false) }}),
		row(timeField(t("Início (s)", "Start (s)"), &s.start), timeField(t("Fim (s)", "End (s)"), &s.end)),
		Label{AssignTo: &s.peakLabel, TextColor: p.muted, Font: font(10, false)},
		PushButton{Text: t("Restaurar duração original", "Restore original duration"), OnClicked: func() {
			if !s.ready() {
				return
			}
			item := &s.items[s.index]
			c := s.clips[item.ID]
			item.Start, item.End = c.Start, c.End
			if item.End-item.Start > 180 {
				item.Start = max(0, min(c.Peak-90, c.End-180))
				item.End = item.Start + 180
			}
			s.choose()
		}})
	captions := column(&s.panels[2], title(t("Estilo da legenda", "Caption style")),
		ComboBox{AssignTo: &s.style, Model: []string{t("Sem legendas", "No captions"), t("Clássica  ·  Branco", "Classic  ·  White"), t("Impacto  ·  AMARELO", "Impact  ·  YELLOW"), t("Neon  ·  Ciano", "Neon  ·  Cyan"), t("Caixa  ·  Fundo preto", "Box  ·  Black background")}, CurrentIndex: 0, OnCurrentIndexChanged: s.change},
		note(t("Transcrição", "Transcript")),
		TextEdit{AssignTo: &s.words, MinSize: Size{Height: 142}, VScroll: true, OnTextChanged: func() {
			if !s.ready() {
				return
			}
			text := s.words.Text()
			s.items[s.index].Text = &text
			s.change()
		}},
		Label{Text: t("Editar redistribui a fala ao longo do Short.", "Edits redistribute speech across the Short."), TextColor: p.muted, Font: font(10, false)},
		PushButton{Text: t("Restaurar transcrição", "Restore transcript"), OnClicked: func() {
			if s.ready() {
				s.items[s.index].Text = nil
				s.choose()
			}
		}},
	)
	right := ScrollView{AssignTo: &s.right, MinSize: Size{Width: 410}, StretchFactor: 8, Background: solid(p.base), Layout: Grid{Columns: 1, MarginsZero: true}, Children: []Widget{
		Composite{AssignTo: &s.fields, Layout: VBox{Margins: Margins{Left: 16, Top: 10, Right: 16, Bottom: 10}, Spacing: 8}, Children: []Widget{
			row(tab(0, t("CÂMERA", "CAMERA")), tab(1, t("EDITAR", "EDIT")), tab(2, t("LEGENDAS", "CAPTIONS")), HSpacer{}),
			camera, edit, captions, VSpacer{},
			PushButton{Text: t("Aplicar visual a todos", "Apply look to all"), ToolTipText: t("Copia câmera, enquadramento e estilo da legenda. Mantém os tempos e o texto de cada Short.", "Copy framing, camera and caption style. Keep each Short’s timing and text."), OnClicked: s.copyLook},
			row(PushButton{Text: t("Remover Short", "Remove Short"), OnClicked: func() {
				if !s.ready() {
					return
				}
				s.items = slices.Delete(s.items, s.index, s.index+1)
				s.refresh("")
			}}, PushButton{Text: t("Exportar todos", "Export all"), OnClicked: func() { s.export(true) }}),
			PushButton{Name: "primary", Text: t("EXPORTAR ESTE SHORT", "EXPORT THIS SHORT"), MinSize: Size{Height: 40}, OnClicked: func() { s.export(false) }},
		}},
	}}
	return Composite{AssignTo: &s.root, Visible: false, StretchFactor: 30, Layout: VBox{MarginsZero: true, Spacing: 4}, Children: []Widget{
		Composite{AssignTo: &s.compactBar, Visible: false, Layout: HBox{MarginsZero: true}, Children: []Widget{
			page(0, t("LISTA", "LIST")), page(1, t("PRÉVIA", "PREVIEW")), page(2, t("AJUSTES", "SETTINGS")),
		}},
		Composite{StretchFactor: 20, Layout: HBox{MarginsZero: true, SpacingZero: true}, Children: []Widget{left, monitor, right}},
	}}
}

type shortRows struct{ s *shortsDesk }

func (r shortRows) ItemHeightDependsOnWidth() bool  { return false }
func (r shortRows) DefaultItemHeight() int          { return walk.IntFrom96DPI(66, r.s.queue.DPI()) }
func (r shortRows) ItemHeight(index, width int) int { return r.DefaultItemHeight() }
func (r shortRows) StyleItem(st *walk.ListItemStyle) {
	s := r.s
	i, c, b := st.Index(), st.Canvas(), st.Bounds()
	if !s.active || i < 0 || i >= len(s.items) || c == nil {
		return
	}
	p := s.u.colors()
	it := s.items[i]
	clip := s.clips[it.ID]
	fill(c, p.base, b)
	b.Y += 3
	b.Height -= 6
	bg, bar := p.panel, p.raised
	if i == s.queue.CurrentIndex() {
		bg, bar = p.raised, p.accent
	}
	fill(c, bg, b)
	fill(c, bar, walk.Rectangle{X: b.X, Y: b.Y, Width: 4, Height: b.Height})
	x := b.X + 12
	if clip.Thumbnail != "" {
		img, ok := s.thumbs[clip.ID]
		if !ok {
			img, _, _, _ = loadJPEG(filepath.Join(cacheDir(), s.u.project.Project, "thumbs", clip.Thumbnail))
			s.thumbs[clip.ID] = img
		}
		if img != nil {
			c.DrawImageStretched(img, walk.Rectangle{X: x, Y: b.Y + 10, Width: 65, Height: 40})
			x += 74
		}
	}
	flags := walk.TextSingleLine | walk.TextEndEllipsis | walk.TextNoPrefix | walk.TextVCenter
	box := walk.Rectangle{X: x, Y: b.Y + 5, Width: b.X + b.Width - x - 6, Height: 24}
	c.DrawText(clip.Name, s.queue.Font(), p.ink, box, flags)
	box.Y += 24
	c.DrawText(fmt.Sprintf("%.0f pts   ·   %s", clip.Score*100, formatClipDuration(it.End-it.Start)), s.queue.Font(), p.muted, box, flags)
}

// Work in the Short's own time scale, while the number fields use VOD seconds.
func (s *shortsDesk) trimTrack() Widget {
	p := s.u.colors()
	return CustomWidget{AssignTo: &s.track, MinSize: Size{Height: 68}, MaxSize: Size{Height: 68}, Font: font(9, true), PaintMode: PaintBuffered, InvalidatesOnResize: true,
		ToolTipText: s.u.t("Clique para posicionar a prévia. A linha branca indica o pico.", "Click to seek. The white line marks the peak."),
		OnMouseDown: func(x, y int, button walk.MouseButton) {
			if !s.ready() || button != walk.LeftButton {
				return
			}
			s.seek.SetValue(max(0, min(1000, x*1000/max(1, s.track.ClientBoundsPixels().Width-1))))
		},
		Paint: func(c *walk.Canvas, _ walk.Rectangle) error {
			r := s.track.ClientBounds()
			fill(c, p.base, r)
			if s.index < 0 || s.index >= len(s.items) || r.Width < 1 {
				return nil
			}
			it := s.items[s.index]
			dur := it.End - it.Start
			if dur <= 0 {
				return nil
			}
			x := s.seek.Value() * (r.Width - 1) / 1000
			peak := int((s.clips[it.ID].Peak - it.Start) / dur * float64(r.Width-1))
			fill(c, p.raised, walk.Rectangle{Y: 27, Width: r.Width, Height: 30})
			fill(c, p.accent, walk.Rectangle{Y: 27, Width: x, Height: 30})
			fill(c, p.ink, walk.Rectangle{X: peak, Y: 22, Width: 2, Height: 40})
			fill(c, p.accent, walk.Rectangle{X: x - 2, Y: 21, Width: 4, Height: 42})
			for j := 0; j <= 4; j++ {
				pos := j * (r.Width - 1) / 4
				start := max(0, min(r.Width-64, pos-32))
				align := walk.TextCenter
				if j == 0 {
					align = walk.TextLeft
				} else if j == 4 {
					align = walk.TextRight
				}
				c.DrawText(fmt.Sprintf("%.1f s", dur*float64(j)/4), s.track.Font(), p.muted, walk.Rectangle{X: start, Width: 64, Height: 20}, walk.TextSingleLine|align)
			}
			return nil
		}}
}

func (s *shortsDesk) trimHere(start bool) {
	if !s.ready() {
		return
	}
	it := s.items[s.index]
	at := round3(it.Start + (it.End-it.Start)*float64(s.seek.Value())/1000)
	if start != (at <= s.clips[it.ID].Peak) {
		s.u.status.SetText(s.u.t("Escolha o início antes do pico e o fim depois dele.", "Select a start before the peak and an end after it."))
		return
	}
	s.syncing = true
	if start {
		s.start.SetValue(at)
		s.seek.SetValue(0)
	} else {
		s.end.SetValue(at)
		s.seek.SetValue(1000)
	}
	s.syncing = false
	s.change()
}
