package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"math/rand/v2"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"time"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
)

// A Short is a separate cut of a highlight. Never write these edits into the review.
type shortLook struct {
	Layout  string      `json:"layout"`
	X       int         `json:"x"`
	Y       int         `json:"y"`
	Zoom    int         `json:"zoom"`
	Size    int         `json:"size"`
	Camera  *FacecamROI `json:"camera,omitempty"`
	Bottom  bool        `json:"bottom"`
	Caption string      `json:"caption"`
}
type shortItem struct {
	ID    string  `json:"id"`
	Start float64 `json:"start"`
	End   float64 `json:"end"`
	Text  *string `json:"text,omitempty"`
	shortLook
}

type shortDraft struct {
	Items         []shortItem `json:"items"`
	Chronological bool        `json:"chronological"`
	Length        int         `json:"length"`
	Selected      string      `json:"selected"`
}

var shortLayouts = []string{"crop", "fit", "split", "circle", "box"}
var shortStyles = []string{"off", "classic", "impact", "neon", "box"}

const compactShortsWidth = 1020

type shortsDesk struct {
	u                              *desk
	active, syncing, chronological bool
	items                          []shortItem
	clips                          map[string]Clip
	thumbs                         map[string]walk.Image
	index, page                    int

	root, compactBar, monitor, host, fields, cameraOptions, position *walk.Composite
	left, right                                                      *walk.ScrollView
	track                                                            *walk.CustomWidget
	panels                                                           [3]*walk.Composite
	tabs                                                             [3]*walk.PushButton
	pages                                                            [3]*walk.PushButton
	score, order, play, random, generateBtn                          *walk.PushButton
	queue                                                            *walk.ListBox
	count, length, seek, x, y, zoom, size                            *walk.Slider
	quantity, duration, heading, interval, summary, peakLabel        *walk.Label
	start, end                                                       *walk.NumberEdit
	layout, style                                                    *walk.ComboBox
	bottom, guides                                                   *walk.CheckBox
	words                                                            *walk.TextEdit
	image                                                            *walk.ImageView
	bitmap                                                           walk.Image
	cancel                                                           context.CancelFunc
}

func (s *shortsDesk) arrange() {
	compact := s.u.mw.ClientBounds().Width < compactShortsWidth
	s.compactBar.SetVisible(compact)
	for i, panel := range []walk.Widget{s.left, s.monitor, s.right} {
		panel.SetVisible(!compact || s.page == i)
		selectTab(s.pages[i], s.page == i)
	}
	width := 300
	if compact {
		width = 0
	}
	s.left.SetMinMaxSize(walk.Size{Width: 270}, walk.Size{Width: width})
}

func (s *shortsDesk) section(i int) {
	for j, p := range s.panels {
		p.SetVisible(j == i)
		selectTab(s.tabs[j], i == j)
	}
}

func (s *shortsDesk) path() string {
	p := s.u.project
	return filepath.Join(cacheDir(), p.Project, "shorts-"+p.Run+".json")
}

func (s *shortsDesk) save() {
	if !s.active {
		return
	}
	path := s.path()
	draft := shortDraft{Items: s.items, Chronological: s.chronological, Length: s.length.Value()}
	if s.ready() {
		draft.Selected = s.items[s.index].ID
	}
	data, err := json.Marshal(draft)
	if err == nil {
		err = os.WriteFile(path+".tmp", data, 0600)
	}
	if err == nil {
		err = os.Rename(path+".tmp", path)
	}
	if err != nil {
		s.u.error(err)
	}
}

func (s *shortsDesk) close() {
	if !s.active {
		return
	}
	s.save()
	s.stop()
	s.clear()
	for _, b := range s.thumbs {
		if b != nil {
			b.Dispose()
		}
	}
	s.thumbs = nil
	s.active = false
	selectTab(s.u.shortTab, false)
	s.u.controls()
	s.u.showEditor(s.u.postOpen)
	s.u.status.SetText("")
}

func (s *shortsDesk) open() {
	u := s.u
	if s.active || u.busy {
		return
	}
	u.stopPreview()
	s.clips = map[string]Clip{}
	s.thumbs = map[string]walk.Image{}
	for _, c := range u.project.Clips {
		if c.Status != "rejected" && c.Peak >= 0 && c.Peak < u.project.Meta.Duration {
			s.clips[c.ID] = c
		}
	}
	s.active = true
	s.syncing = true
	s.page = 1
	u.controls()
	for _, b := range []*walk.PushButton{u.reviewTab, u.editTab, u.postTab} {
		selectTab(b, false)
	}
	selectTab(u.shortTab, true)
	s.section(0)
	s.count.SetRange(1, max(2, len(s.clips)))
	s.count.SetEnabled(len(s.clips) > 1)
	s.count.SetValue(max(1, min(5, len(s.clips))))
	s.generateBtn.SetEnabled(len(s.clips) > 0)
	data, err := os.ReadFile(s.path())
	var saved shortDraft
	restored := err == nil && json.Unmarshal(data, &saved) == nil
	s.items = nil
	if !restored {
		saved = shortDraft{}
	}
	s.chronological = saved.Chronological
	s.length.SetValue(max(0, min(36, saved.Length)))
	s.labels()
	for _, item := range saved.Items {
		if c, ok := s.clips[item.ID]; ok && item.Start >= 0 && item.Start <= c.Peak && c.Peak < item.End && item.End <= u.project.Meta.Duration+.0001 && slices.Contains(shortLayouts, item.Layout) && slices.Contains(shortStyles, item.Caption) {
			s.items = append(s.items, item)
		}
	}
	s.syncing = false
	if restored {
		if len(s.items) > 0 {
			s.count.SetValue(len(s.items))
			s.labels()
		}
		s.refresh(saved.Selected)
	} else {
		s.generate()
	}
}

func (s *shortsDesk) labels() {
	if !s.active {
		return
	}
	s.quantity.SetText(fmt.Sprint(min(s.count.Value(), len(s.clips))))
	length := "Auto"
	if n := s.length.Value(); n > 0 {
		length = fmt.Sprintf("%d s", 5*n)
	}
	s.duration.SetText(length)
}

func (s *shortsDesk) create(c Clip) shortItem {
	a, b := c.Start, c.End
	duration := s.u.project.Meta.Duration
	if n := s.length.Value(); n > 0 || b-a > 180 || a > c.Peak || b <= c.Peak {
		length := 180.
		if n > 0 {
			length = float64(5 * n)
		}
		a = max(0, min(c.Peak-length*.55, duration-length))
		b = min(duration, a+length)
	}
	look := shortLook{Layout: "crop", X: 50, Y: 50, Zoom: 100, Size: 30, Camera: s.u.project.Meta.Facecam, Caption: "off"}
	if look.Camera != nil {
		look.Layout = "split"
	}
	return shortItem{ID: c.ID, Start: max(0, round3(a)), End: min(duration, round3(b)), shortLook: look}
}

func (s *shortsDesk) generate() {
	if len(s.items) > 0 && walk.MsgBox(s.u.mw, title, s.u.t("Substituir os Shorts atuais e seus ajustes?", "Replace the current Shorts and their edits?"), walk.MsgBoxYesNo|walk.MsgBoxIconQuestion) != walk.DlgCmdYes {
		return
	}
	s.items = nil
	for _, c := range s.u.project.Clips {
		if _, ok := s.clips[c.ID]; ok {
			s.items = append(s.items, s.create(c))
		}
	}
	s.chronological = false
	s.sort()
	s.items = slices.Clip(s.items[:min(s.count.Value(), len(s.items))])
	s.refresh("")
}

func (s *shortsDesk) addRandom() {
	available := map[string]Clip{}
	for id, c := range s.clips {
		available[id] = c
	}
	for _, it := range s.items {
		delete(available, it.ID)
	}
	if len(available) == 0 {
		return
	}
	idx := rand.IntN(len(available))
	for id, c := range available {
		if idx == 0 {
			s.items = append(s.items, s.create(c))
			s.refresh(id)
			return
		}
		idx--
	}
}

func (s *shortsDesk) sort() {
	sort.SliceStable(s.items, func(i, j int) bool {
		a, b := s.items[i], s.items[j]
		if s.chronological {
			return a.Start < b.Start
		}
		return s.clips[a.ID].Score > s.clips[b.ID].Score
	})
}

func (s *shortsDesk) refresh(id string) {
	s.syncing = true
	s.sort()
	selectTab(s.score, !s.chronological)
	selectTab(s.order, s.chronological)
	names := []string{}
	selected := 0
	for i, it := range s.items {
		names = append(names, s.clips[it.ID].Name)
		if it.ID == id {
			selected = i
		}
	}
	s.queue.SetModel(names)
	s.random.SetEnabled(len(names) < len(s.clips))
	s.fields.SetEnabled(len(names) > 0)
	s.monitor.SetEnabled(len(names) > 0)
	s.summary.SetText(fmt.Sprintf("%d / %d", len(names), len(s.clips)))
	if len(names) > 0 {
		s.queue.SetCurrentIndex(selected)
	}
	s.syncing = false
	s.choose()
}

func (s *shortsDesk) choose() {
	if !s.active || s.syncing {
		return
	}
	s.stop()
	s.clear()
	s.index = s.queue.CurrentIndex()
	s.syncing = true
	defer func() { s.syncing = false }()
	s.queue.Invalidate()
	s.track.Invalidate()
	if s.index < 0 || s.index >= len(s.items) {
		s.heading.SetText(s.u.t("Sem Shorts", "No Shorts"))
		s.interval.SetText("")
		s.peakLabel.SetText("")
		s.words.SetText("")
		s.u.status.SetText(s.u.t("Gere Shorts com destaques pendentes ou aprovados.", "Generate Shorts from pending or approved highlights."))
		return
	}
	it := s.items[s.index]
	c := s.clips[it.ID]
	s.heading.SetText(c.Name)
	s.peakLabel.SetText(fmt.Sprintf(s.u.t("Pico em %.3f s    ·    Máximo de 180 s", "Peak at %.3f s    ·    180 s maximum"), c.Peak))
	s.layout.SetCurrentIndex(slices.Index(shortLayouts, it.Layout))
	s.style.SetCurrentIndex(slices.Index(shortStyles, it.Caption))
	s.start.SetValue(it.Start)
	s.end.SetValue(it.End)
	s.x.SetValue(it.X)
	s.y.SetValue(it.Y)
	s.zoom.SetValue(it.Zoom)
	s.size.SetValue(it.Size)
	s.bottom.SetChecked(it.Bottom)
	words := c.Transcript
	if it.Text != nil {
		words = *it.Text
	}
	s.words.SetText(words)
	s.seek.SetValue(int(math.Round(1000 * (c.Peak - it.Start) / (it.End - it.Start))))
	s.updateOptions()
	s.render(false)
}

func (s *shortsDesk) ready() bool {
	return s.active && !s.syncing && s.index >= 0 && s.index < len(s.items)
}

func (s *shortsDesk) updateOptions() {
	layout := s.layout.CurrentIndex()
	s.cameraOptions.SetVisible(layout >= 2)
	s.position.SetVisible(layout != 1)
}

func (s *shortsDesk) change() {
	if !s.ready() {
		return
	}
	it := &s.items[s.index]
	a, b := s.start.Value(), s.end.Value()
	peak := s.clips[it.ID].Peak
	if a > peak || b <= peak || b > s.u.project.Meta.Duration+.0001 || b-a > 180.0001 {
		s.stop()
		s.u.status.SetText(fmt.Sprintf(s.u.t("Mantenha o pico em %.3f s dentro do corte de até 180 s. Alteração não aplicada.", "Keep peak %.3f s inside a cut of up to 180 s. Change not applied."), peak))
		return
	}
	it.Start, it.End = a, b
	it.Layout = shortLayouts[s.layout.CurrentIndex()]
	it.Caption = shortStyles[s.style.CurrentIndex()]
	it.X, it.Y, it.Zoom, it.Size = s.x.Value(), s.y.Value(), s.zoom.Value(), s.size.Value()
	it.Bottom = s.bottom.Checked()
	s.updateOptions()
	s.queue.Invalidate()
	s.render(false)
}

func (s *shortsDesk) copyLook() {
	if !s.ready() {
		return
	}
	for i := range s.items {
		s.items[i].shortLook = s.items[s.index].shortLook
	}
	s.u.status.SetText(s.u.t("Visual aplicado a todos os Shorts. Tempos e textos preservados.", "Look applied to all Shorts. Timing and text preserved."))
}

func (s *shortsDesk) export(all bool) {
	if !s.ready() {
		return
	}
	item := s.items[s.index]
	if math.Abs(item.Start-s.start.Value()) > .0005 || math.Abs(item.End-s.end.Value()) > .0005 {
		s.change()
		return
	}
	s.stop()
	s.save()

	items := []shortItem{item}
	if all {
		items = slices.Clone(s.items)
		if s.chronological {
			sort.SliceStable(items, func(i, j int) bool { return items[i].Start < items[j].Start })
		}
	}
	for _, it := range items {
		if it.Camera == nil && it.Layout != "fit" && it.Layout != "crop" {
			s.refresh(it.ID)
			s.section(0)
			s.page = 2
			s.arrange()
			return
		}
	}
	s.u.operate(map[string]any{"action": "short_export", "shorts": items})
}

func (s *shortsDesk) clear() {
	s.image.SetImage(nil)
	if s.bitmap != nil {
		s.bitmap.Dispose()
		s.bitmap = nil
	}
}

func (s *shortsDesk) stop() {
	if s.cancel != nil {
		s.cancel()
		s.cancel = nil
	}
	s.u.stopPreview()
	s.play.SetText(s.u.t("Reproduzir", "Play"))
}

func (s *shortsDesk) chooseCam() {
	if !s.ready() {
		return
	}
	s.stop()
	u := s.u
	win := u.mw
	it := &s.items[s.index]
	peak, path := s.clips[it.ID].Peak, u.project.Meta.Path
	ctx, cancel := context.WithCancel(context.Background())
	s.cancel = cancel
	u.status.SetText(u.t("Buscando quadro…", "Loading frame…"))
	go func() {
		probe, err := probeVideoSync(ctx, path, &peak, true)
		win.Synchronize(func() {
			if ctx.Err() != nil {
				return
			}
			if err != nil {
				u.error(err)
				return
			}
			roi, ok := u.facecamDialog(win, path, probe, it.Camera)
			if ok {
				it.Camera = roi
				s.syncing = true
				if roi == nil {
					s.layout.SetCurrentIndex(0)
				} else if s.layout.CurrentIndex() < 2 {
					s.layout.SetCurrentIndex(2)
				}
				s.syncing = false
			}
			s.change()
		})
	}()
}

// Debounce scrubbing and ignore stale worker results, including those from a previous window.
func (s *shortsDesk) render(play bool) {
	s.stop()
	u := s.u
	win := u.mw
	it := s.items[s.index]
	pos := (it.End - it.Start) * float64(s.seek.Value()) / 1000
	s.track.Invalidate()
	s.interval.SetText(fmt.Sprintf("%.1f / %.1f s", pos, it.End-it.Start))
	if s.layout.CurrentIndex() >= 2 && it.Camera == nil {
		s.clear()
		u.status.SetText(u.t("Marque a câmera no vídeo para usar este formato.", "Select the camera in the video to use this layout."))
		return
	}
	action := "short_frame"
	delay := 200 * time.Millisecond
	if play {
		action = "short_play"
		delay = 0
		s.play.SetText(u.t("Parar", "Stop"))
	}
	u.status.SetText(u.t("Preparando prévia vertical…", "Preparing portrait preview…"))
	req := map[string]any{"action": action, "shorts": []shortItem{it}, "project": u.project.Project, "run": u.project.Run, "guides": s.guides.Checked(), "position": it.Start + pos}
	ctx, cancel := context.WithCancel(context.Background())
	s.cancel = cancel
	if play {
		u.previewCancel = func() { cancel(); s.play.SetText(u.t("Reproduzir", "Play")) }
	}
	go func() {
		select {
		case <-ctx.Done():
			return
		case <-time.After(delay):
		}
		dir, err := os.MkdirTemp("", "vodcut-short-")
		var raw string
		if err == nil {
			req["cancel"] = filepath.Join(dir, "cancel")
			raw, err = runWorker(ctx, req, func(string, int) {})
		}
		if ctx.Err() != nil {
			os.RemoveAll(dir)
			return
		}
		win.Synchronize(func() {
			if ctx.Err() != nil {
				os.RemoveAll(dir)
				return
			}
			var result struct{ Path, Transcript string }
			if err == nil {
				err = json.Unmarshal([]byte(raw), &result)
			}
			if err == nil && it.Text == nil && s.words.Text() != result.Transcript {
				s.syncing = true
				s.words.SetText(result.Transcript)
				s.syncing = false
			}
			if err == nil && play {
				s.startPlayer(ctx, cancel, result.Path, dir)
				return
			}
			defer os.RemoveAll(dir)
			if err == nil {
				var img walk.Image
				img, _, _, err = loadJPEG(result.Path)
				if err == nil {
					s.clear()
					s.bitmap = img
					s.image.SetImage(img)
				}
			}
			s.stop()
			if err != nil {
				u.status.SetText(err.Error())
				if play {
					u.error(err)
				}
				return
			}
			if s.guides.Checked() {
				u.status.SetText(u.t("As guias vermelhas aparecem só na prévia.", "Red guides appear in the preview only."))
			} else {
				u.status.SetText(u.t("Prévia vertical   ·   Exportação em 1080 × 1920", "Portrait preview   ·   1080 × 1920 export"))
			}
		})
	}()
}

func (s *shortsDesk) startPlayer(ctx context.Context, cancel context.CancelFunc, path, dir string) {
	var panel, frame *walk.Composite
	s.u.previewCancel = func() {
		cancel()
		s.host.SetVisible(false)
		s.image.SetVisible(true)
		if panel != nil {
			panel.Dispose()
		}
		s.play.SetText(s.u.t("Reproduzir", "Play"))
		// Give FFplay time to release the file on Windows.
		time.AfterFunc(time.Second, func() { os.RemoveAll(dir) })
	}
	view := Composite{AssignTo: &panel, Layout: VBox{MarginsZero: true}, Children: []Widget{
		Composite{AssignTo: &frame, Background: solid(rgb(0x09090b)), StretchFactor: 10, Layout: VBox{MarginsZero: true}},
	}}
	if err := view.Create(NewBuilder(s.host)); err != nil {
		s.stop()
		s.u.error(err)
		return
	}
	s.image.SetVisible(false)
	s.host.SetVisible(true)
	s.u.status.SetText(s.u.t("Reproduzindo Short…", "Playing Short…"))
	s.u.portablePreview(ctx, frame, panel, path, 0)
}
