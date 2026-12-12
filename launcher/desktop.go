package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"image/jpeg"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"

	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
	"github.com/lxn/win"
	"golang.org/x/sys/windows"
)

const title = "VODCut Studio"

type categoryDef struct {
	id, pt, en string
}

var clipCategories = []categoryDef{
	{id: "funny", pt: "Engraçado", en: "Funny"},
	{id: "intense", pt: "Intenso", en: "Intense"},
	{id: "cute", pt: "Fofo", en: "Cute"},
	{id: "story", pt: "História marcante", en: "Memorable story"},
}

type statusFilterDef struct {
	id, pt, en string
}

var statusFilters = []statusFilterDef{
	{id: "all", pt: "Status", en: "Status"},
	{id: "pending", pt: "Pendentes", en: "Pending"},
	{id: "approved", pt: "Aprovados", en: "Approved"},
	{id: "rejected", pt: "Rejeitados", en: "Rejected"},
}

type settings struct{ Theme, Lang string }

type desk struct {
	wordmark, editActions                 *walk.Composite
	explore                               *walk.PushButton
	scrubbing                             bool
	building, populating                  bool
	cutFields, postFields                 *walk.Composite
	reviewTab, editTab, postTab, shortTab *walk.PushButton
	nav                                   *walk.Composite
	shorts                                *shortsDesk
	overview                              *walk.CustomWidget
	editorTitle                           *walk.Label
	postOpen, editing                     bool
	transcriptBox                         *walk.Composite
	interval                              *walk.Label

	previewCancel       context.CancelFunc
	previewHost         *walk.Composite
	welcome, reviewArea *walk.Composite
	welcomeLoad         *walk.PushButton
	queuePane           *walk.ScrollView
	editorPane          *walk.ScrollView
	paneSwitch          *walk.PushButton
	compact, listOpen   bool
	settings
	prefs, aiPrefs, optsPrefs              string
	ai                                     AISettings
	project                                Review
	mw                                     *walk.MainWindow
	catFilter, statusFilter, clipCategory  *walk.ComboBox
	filterCat, filterStatus                string
	visible                                []int
	queue                                  *walk.ListBox
	file, status, reason                   *walk.Label
	queueTitle, queueSummary               *walk.Label
	image                                  *walk.ImageView
	bitmap                                 walk.Image
	name, contextNote, hashtags            *walk.LineEdit
	start, end                             *walk.NumberEdit
	description, words                     *walk.TextEdit
	load, prefsBtn, preview, copyPostBtn   *walk.PushButton
	approve, reject, save, export, stop    *walk.PushButton
	approveAllBtn, rejectAllBtn            *walk.PushButton
	progress                               *walk.ProgressBar
	source, chat                           string
	index                                  int
	settingsChanged, busy, restoring       bool
	cancelTask                             context.CancelFunc
	cancelPath, activeAction               string
	stopTimer                              *time.Timer
	opts                                   options
	longMinutes                            int
	exportFormats                          []string
	exportVertical                         bool
	hasDraft                               bool
	draftName, draftCategory, draftContext string
	draftDescription, draftHashtags        string
	draftStart, draftEnd                   float64
	advanceAfterEdit, advanceFocusQueue    bool
}

func message(s string) { walk.MsgBox(nil, title, s, walk.MsgBoxIconError) }
func (u *desk) t(pt, en string) string {
	if u.Lang == "en" {
		return en
	}
	return pt
}
func font(n int, b bool) Font                { return Font{Family: "Open Sans", PointSize: n, Bold: b} }
func solid(color walk.Color) SolidColorBrush { return SolidColorBrush{Color: color} }
func (u *desk) error(err error)              { walk.MsgBox(u.mw, title, err.Error(), walk.MsgBoxIconError) }

func (u *desk) categoryLabel(id string) string {
	for _, cat := range clipCategories {
		if cat.id == id {
			return u.t(cat.pt, cat.en)
		}
	}
	return u.t(clipCategories[0].pt, clipCategories[0].en)
}

func categoryIndex(id string) int {
	for i, cat := range clipCategories {
		if cat.id == id {
			return i
		}
	}
	return 0
}

func clipHasCategory(c Clip, cat string) bool {
	if cat == "" || cat == "all" {
		return true
	}
	if c.Category == cat {
		return true
	}
	for _, item := range c.Categories {
		if item == cat {
			return true
		}
	}
	return false
}

func clipHasStatus(c Clip, status string) bool {
	if status == "" || status == "all" {
		return true
	}
	s := c.Status
	if s == "" {
		s = "pending"
	}
	return s == status
}

func formatClipDuration(sec float64) string {
	n := int(math.Round(sec))
	if n < 0 {
		n = 0
	}
	if n < 60 {
		return fmt.Sprintf("%ds", n)
	}
	return fmt.Sprintf("%dm%02ds", n/60, n%60)
}

func formatTotalDuration(sec float64) string {
	n := int(math.Round(sec))
	if n < 0 {
		n = 0
	}
	if n >= 3600 {
		return fmt.Sprintf("%02d:%02d:%02d", n/3600, (n/60)%60, n%60)
	}
	return fmt.Sprintf("%02d:%02d", n/60, n%60)
}

func desktop() error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	mutex, err := windows.CreateMutex(nil, false, syscall.StringToUTF16Ptr("Local\\VODCutStudio-Native"))
	if mutex != 0 {
		defer windows.CloseHandle(mutex)
	}
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		if h := win.FindWindow(nil, syscall.StringToUTF16Ptr(title)); h != 0 {
			if win.IsIconic(h) {
				win.ShowWindow(h, win.SW_RESTORE)
			}
			win.SetForegroundWindow(h)
		}
		return nil
	}
	if err != nil {
		return err
	}
	base, err := os.UserCacheDir()
	if err != nil {
		return err
	}
	loadStudioFonts()
	aiPrefsPath := filepath.Join(base, "VODCutStudio", "ai_settings.json")
	u := desk{
		prefs:         filepath.Join(base, "VODCutStudio", "appearance.json"),
		aiPrefs:       aiPrefsPath,
		optsPrefs:     filepath.Join(base, "VODCutStudio", "user_options.json"),
		ai:            loadAISettings(aiPrefsPath),
		settings:      settings{"red", "en"},
		filterCat:     "all",
		filterStatus:  "all",
		longMinutes:   15,
		exportFormats: []string{"xml"},
		opts: options{
			preset:         "funny_moments",
			outputLang:     "en",
			speechLang:     "auto",
			transcribe:     true,
			audio:          true,
			voiceIsolation: true,
			audioTrack:     -1,
			min:            5,
			max:            55,
			limit:          60,
		},
	}
	if b, err := os.ReadFile(u.prefs); err == nil {
		_ = json.Unmarshal(b, &u.settings)
	}
	u.loadUserOptions()
	first := true
	for {
		u.settingsChanged = false
		if err := u.build(); err != nil {
			return err
		}
		u.populate()
		if u.hasDraft {
			u.name.SetText(u.draftName)
			_ = u.start.SetValue(u.draftStart)
			_ = u.end.SetValue(u.draftEnd)
			_ = u.clipCategory.SetCurrentIndex(categoryIndex(u.draftCategory))
			u.contextNote.SetText(u.draftContext)
			u.description.SetText(u.draftDescription)
			u.hashtags.SetText(u.draftHashtags)
			u.hasDraft = false
		}
		u.showEditor(u.postOpen)
		if first {
			first = false
			u.restoring = true
			u.controls()
			w := u.mw
			w.Starting().Attach(func() {
				go func() {
					p, err := lastReview()
					w.Synchronize(func() {
						u.restoring = false
						u.project = p
						u.source = p.Meta.Path
						if p.Meta.Facecam != nil && u.opts.facecamROI == nil {
							cp := *p.Meta.Facecam
							u.opts.facecamROI = &cp
						}
						u.populate()
						if err != nil {
							u.status.SetText(u.t("A revisão anterior não pôde ser recuperada.", "Could not restore the previous review."))
						}
					})
				}()
			})
		}
		u.mw.Closing().Attach(func(cancel *bool, _ walk.CloseReason) {
			if u.busy && !u.settingsChanged {
				if walk.MsgBox(u.mw, title, u.t("Interromper o processamento e fechar?", "Stop processing and close?"), walk.MsgBoxYesNo|walk.MsgBoxIconQuestion) != walk.DlgCmdYes {
					*cancel = true
					return
				}
				if u.cancelTask != nil {
					u.cancelTask()
				}
			}
			u.shorts.close()
			u.stopPreview()
		})
		u.mw.Run()

		if u.bitmap != nil {
			u.bitmap.Dispose()
			u.bitmap = nil
		}
		if !u.settingsChanged {
			return nil
		}
	}
}

func (u *desk) appearance(theme, lang string) {
	if u.busy || u.restoring {
		return
	}
	if theme == u.Theme && lang == u.Lang {
		return
	}
	u.hasDraft = true
	u.draftName = u.name.Text()
	u.draftStart = u.start.Value()
	u.draftEnd = u.end.Value()
	if idx := u.clipCategory.CurrentIndex(); idx >= 0 && idx < len(clipCategories) {
		u.draftCategory = clipCategories[idx].id
	}
	u.draftContext = u.contextNote.Text()
	u.draftDescription = u.description.Text()
	u.draftHashtags = u.hashtags.Text()
	u.Theme, u.Lang = theme, lang
	b, _ := json.Marshal(u.settings)
	if err := os.MkdirAll(filepath.Dir(u.prefs), 0755); err == nil {
		_ = os.WriteFile(u.prefs, b, 0644)
	}
	u.settingsChanged = true
	u.mw.Close()
}

func (u *desk) build() error {
	u.building = true
	u.shorts = &shortsDesk{u: u}
	defer func() { u.building = false }()
	t := u.t
	p := u.colors()
	body, panel, ink, muted := p.base, p.panel, p.ink, p.muted
	filterLabels := []string{t("Categorias", "Categories")}
	catLabels := make([]string, len(clipCategories))
	filterIdx := 0
	for i, cat := range clipCategories {
		lbl := t(cat.pt, cat.en)
		catLabels[i] = lbl
		filterLabels = append(filterLabels, lbl)
		if u.filterCat == cat.id {
			filterIdx = i + 1
		}
	}
	statusLabels := make([]string, len(statusFilters))
	statusIdx := 0
	for i, sf := range statusFilters {
		statusLabels[i] = t(sf.pt, sf.en)
		if u.filterStatus == sf.id {
			statusIdx = i
		}
	}
	caption := func(s string) Label { return Label{Text: s, TextColor: muted, NoPrefix: true, Font: font(10, true)} }
	field := func(label string, input Widget, weight int) Composite {
		return Composite{StretchFactor: weight, Layout: VBox{MarginsZero: true, Spacing: 3}, Children: []Widget{caption(label), input}}
	}
	view := MainWindow{
		AssignTo: &u.mw, Title: title, Font: font(11, false), Size: Size{Width: 1240, Height: 800}, MinSize: Size{Width: 520, Height: 380},
		Background: solid(body), Layout: VBox{Alignment: AlignHNearVNear, MarginsZero: true, SpacingZero: true},
		OnKeyDown: u.handleReviewKey,
		OnDropFiles: func(paths []string) {
			if len(paths) > 0 && !u.busy && !u.restoring {
				u.analysisDialog(paths[0])
			}
		},
		Children: []Widget{
			Composite{MaxSize: Size{Height: 64}, Background: solid(body), Layout: HBox{Margins: Margins{Left: 18, Top: 12, Right: 18, Bottom: 12}, Spacing: 10}, Children: []Widget{
				brandMark(p),
				Composite{AssignTo: &u.wordmark, Layout: HBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
					Label{Text: "VODCUT", Font: display(19), TextColor: ink},
					Label{Text: "STUDIO", Font: display(13), TextColor: p.accent},
				}},
				Label{AssignTo: &u.file, Font: font(10, false), TextColor: muted, StretchFactor: 1, EllipsisMode: EllipsisEnd, NoPrefix: true}, HSpacer{},
				Composite{Layout: HBox{MarginsZero: true, Spacing: 9}, OnBoundsChanged: func() {
					// A move of the whole toolbar leaves the button bounds unchanged.
					// Repaint after the parent has finished resizing.
					if !u.building {
						u.mw.Synchronize(func() {
							u.load.Invalidate()
							u.prefsBtn.Invalidate()
							u.export.Invalidate()
						})
					}
				}, Children: []Widget{
					PushButton{AssignTo: &u.load, Text: t("Trocar vídeo…", "Change video…"), OnClicked: u.pickVideo},
					PushButton{AssignTo: &u.prefsBtn, Text: t("Preferências", "Preferences"), OnClicked: u.preferences},
					PushButton{Name: "primary", AssignTo: &u.export, Text: t("Exportar…", "Export…"), MinSize: Size{Width: 116, Height: 35}, OnClicked: u.exportDialog},
				}},
			}},
			Composite{StretchFactor: 50, Background: solid(body), Layout: VBox{Alignment: AlignHNearVNear, Margins: Margins{Left: 0, Top: 0, Right: 0, Bottom: 6}, Spacing: 5}, Children: []Widget{
				u.welcomePanel(),
				Composite{AssignTo: &u.nav, Visible: false, Background: solid(panel), Layout: HBox{Margins: Margins{Left: 12, Top: 0, Right: 12, Bottom: 0}, Spacing: 6}, Children: []Widget{
					PushButton{Name: "reviewTab", AssignTo: &u.reviewTab, Text: "EDITOR", MinSize: Size{Height: 35}, OnClicked: func() { u.shorts.close(); u.editing = false; u.showEditor(false) }},
					PushButton{Name: "editTab", AssignTo: &u.editTab, Text: t("AJUSTAR CORTE", "TRIM CLIP"), MinSize: Size{Height: 35}, OnClicked: func() { u.shorts.close(); u.editing = true; u.showEditor(false) }},
					PushButton{Name: "postTab", AssignTo: &u.postTab, Text: t("TEXTO DO POST", "POST TEXT"), MinSize: Size{Height: 35}, OnClicked: func() { u.shorts.close(); u.showEditor(true) }},
					PushButton{Name: "shortTab", AssignTo: &u.shortTab, Text: "SHORTS", MinSize: Size{Height: 35}, OnClicked: u.shorts.open}, HSpacer{},
				}},
				u.shorts.view(),
				PushButton{AssignTo: &u.paneSwitch, Visible: false, OnClicked: func() {
					u.listOpen = !u.listOpen
					if u.listOpen {
						u.stopPreview()
					}
					u.arrangeReview()
					if u.listOpen {
						u.queue.SetFocus()
					} else {
						u.preview.SetFocus()
					}
				}},
				Composite{AssignTo: &u.reviewArea, StretchFactor: 30, Visible: false, Layout: HBox{MarginsZero: true, SpacingZero: true}, Children: []Widget{
					ScrollView{AssignTo: &u.queuePane, StretchFactor: 2, MinSize: Size{Width: queueWidth}, MaxSize: Size{Width: queueWidth}, Background: solid(body), Layout: Grid{MarginsZero: true, Columns: 1}, Children: []Widget{
						Composite{Background: solid(body), Layout: VBox{Margins: Margins{Left: 16, Top: 12, Right: 16, Bottom: 12}, Spacing: 9}, Children: []Widget{
							Composite{Layout: HBox{MarginsZero: true, Spacing: 9}, MaxSize: Size{Height: 28}, Children: []Widget{
								Composite{Background: solid(p.accent), MinSize: Size{Width: 4, Height: 20}, MaxSize: Size{Width: 4, Height: 20}, Layout: VBox{MarginsZero: true, SpacingZero: true}},
								Label{AssignTo: &u.queueTitle, Font: display(14), TextColor: ink, EllipsisMode: EllipsisEnd, NoPrefix: true}, HSpacer{},
							}},
							Label{AssignTo: &u.queueSummary, Font: font(10, false), TextColor: muted, EllipsisMode: EllipsisEnd, NoPrefix: true},
							Composite{Layout: HBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
								ComboBox{ToolTipText: t("Filtrar destaques por categoria", "Filter highlights by category"),
									AssignTo:     &u.catFilter,
									Model:        filterLabels,
									CurrentIndex: filterIdx,
									OnCurrentIndexChanged: func() {
										if u.building || u.populating {
											return
										}
										idx := u.catFilter.CurrentIndex()
										if idx <= 0 || idx > len(clipCategories) {
											u.filterCat = "all"
										} else {
											u.filterCat = clipCategories[idx-1].id
										}
										u.index = 0
										u.populate()
									},
								},
								ComboBox{ToolTipText: t("Filtrar destaques por status", "Filter highlights by status"),
									AssignTo:     &u.statusFilter,
									Model:        statusLabels,
									CurrentIndex: statusIdx,
									OnCurrentIndexChanged: func() {
										if u.building || u.populating {
											return
										}
										idx := u.statusFilter.CurrentIndex()
										if idx < 0 || idx >= len(statusFilters) {
											u.filterStatus = "all"
										} else {
											u.filterStatus = statusFilters[idx].id
										}
										u.index = 0
										u.populate()
									},
								},
							}},
							ListBox{
								AssignTo:              &u.queue,
								ItemStyler:            clipRows{u},
								Model:                 []string{},
								Font:                  font(10, true),
								MinSize:               Size{Width: 230, Height: 120},
								ToolTipText:           t("Atalhos: A aprovar e avançar · R/Delete rejeitar e avançar · Espaço reproduzir/parar", "Shortcuts: A approve & next · R/Delete reject & next · Space play/stop"),
								OnCurrentIndexChanged: u.selectClip,
								OnItemActivated: func() {
									if u.compact && u.clip() != nil {
										u.listOpen = false
										u.arrangeReview()
										u.preview.SetFocus()
									}
								},
								OnKeyDown: u.handleReviewKey,
							},
							Composite{Layout: HBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
								PushButton{AssignTo: &u.approveAllBtn, Text: t("Aprovar pendentes", "Approve pending"), OnClicked: func() { u.bulkSetPending("approved") }},
								PushButton{AssignTo: &u.rejectAllBtn, Text: t("Rejeitar pendentes", "Reject pending"), OnClicked: func() { u.bulkSetPending("rejected") }},
							}},
						}},
					}},
					ScrollView{AssignTo: &u.editorPane, StretchFactor: 7, Background: solid(panel), Layout: Grid{Columns: 1, MarginsZero: true}, Children: []Widget{
						Composite{Background: solid(panel), Layout: VBox{Margins: Margins{Left: 20, Top: 10, Right: 20, Bottom: 14}, Spacing: 9}, Children: []Widget{
							Label{AssignTo: &u.editorTitle, Font: display(18), TextColor: ink, EllipsisMode: EllipsisEnd, NoPrefix: true},
							ImageView{AssignTo: &u.image, Background: solid(rgb(0x09090b)), Mode: ImageViewModeZoom, MinSize: Size{Height: 106}, StretchFactor: 10},
							Composite{AssignTo: &u.previewHost, Visible: false, StretchFactor: 10, Layout: VBox{MarginsZero: true}},
							Composite{Layout: HBox{MarginsZero: true, Spacing: 7}, Children: []Widget{
								PushButton{Name: "play", AssignTo: &u.preview, Text: t("Reproduzir", "Play"), MinSize: Size{Width: 124, Height: 34}, OnClicked: u.togglePreview},
								PushButton{AssignTo: &u.explore, Text: t("Explorar VOD", "Explore VOD"), MinSize: Size{Height: 34}, OnClicked: u.exploreVOD},
								HSpacer{},
								PushButton{AssignTo: &u.reject, Text: t("Rejeitar", "Reject"), MinSize: Size{Height: 34}, OnClicked: func() { u.edit("edit", "rejected") }},
								PushButton{AssignTo: &u.approve, Text: t("Aprovar corte", "Approve clip"), MinSize: Size{Height: 34}, OnClicked: func() { u.edit("edit", "approved") }},
							}},
							Label{AssignTo: &u.interval, Font: font(10, false), TextColor: muted, NoPrefix: true, EllipsisMode: EllipsisEnd},
							u.highlightTrack(),
							Composite{AssignTo: &u.cutFields, Visible: false, Layout: VBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
								Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
									field(t("Título do corte", "Clip title"), LineEdit{AssignTo: &u.name, MaxLength: 160}, 3),
									field(t("Categoria", "Category"), ComboBox{AssignTo: &u.clipCategory, Model: catLabels, CurrentIndex: 0}, 2),
								}},
								Composite{Layout: HBox{MarginsZero: true, Spacing: 12}, Children: []Widget{
									field(t("Início em segundos", "Start in seconds"), NumberEdit{AssignTo: &u.start, Decimals: 3, MinValue: 0, MaxValue: 9999999, Increment: 0.1}, 1),
									field(t("Fim em segundos", "End in seconds"), NumberEdit{AssignTo: &u.end, Decimals: 3, MinValue: 0, MaxValue: 9999999, Increment: 0.1}, 1),
								}},
								Label{AssignTo: &u.reason, TextColor: muted, EllipsisMode: EllipsisEnd, NoPrefix: true},
							}},
							Composite{AssignTo: &u.transcriptBox, Layout: VBox{MarginsZero: true, Spacing: 3}, Children: []Widget{
								Label{Text: t("TRANSCRIÇÃO", "TRANSCRIPT"), Font: display(10), TextColor: muted},
								TextEdit{AssignTo: &u.words, ReadOnly: true, VScroll: true, MinSize: Size{Height: 46}, MaxSize: Size{Height: 62}},
							}},
							Composite{AssignTo: &u.postFields, Visible: false, Layout: VBox{MarginsZero: true, Spacing: 6}, Children: []Widget{
								Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
									caption(t("Contexto", "Context")), LineEdit{AssignTo: &u.contextNote},
								}},
								caption(t("Descrição para post", "Post description")),
								TextEdit{AssignTo: &u.description, VScroll: true, MinSize: Size{Height: 38}, MaxSize: Size{Height: 64}},
								Composite{Layout: HBox{MarginsZero: true}, Children: []Widget{
									caption(t("Hashtags", "Hashtags")), LineEdit{AssignTo: &u.hashtags},
								}},
							}},
							Composite{AssignTo: &u.editActions, Visible: false, Layout: HBox{MarginsZero: true, Spacing: 7}, Children: []Widget{
								HSpacer{},
								PushButton{AssignTo: &u.copyPostBtn, Text: t("Copiar post", "Copy post"), OnClicked: u.copyPost},
								PushButton{Name: "primary", AssignTo: &u.save, Text: t("Salvar ajustes", "Save edits"), OnClicked: func() { u.edit("edit", "") }},
							}},
						}},
					}},
				}},
				Composite{Layout: HBox{Margins: Margins{Left: 16, Top: 1, Right: 16, Bottom: 1}}, Children: []Widget{
					Label{AssignTo: &u.status, Font: font(9, false), TextColor: muted, StretchFactor: 3, EllipsisMode: EllipsisEnd, NoPrefix: true, Text: ""},
					ProgressBar{AssignTo: &u.progress, MaxValue: 100, MaxSize: Size{Width: 165}, Visible: false},
					PushButton{AssignTo: &u.stop, Text: t("Parar", "Stop"), Visible: false, OnClicked: u.stopOperation},
				}},
			}},
		},
	}
	u.skin(view.Children, body, nil)
	if err := view.Create(); err != nil {
		return err
	}
	u.compact = u.mw.ClientBounds().Width < compactReviewWidth
	u.mw.SizeChanged().Attach(func() {
		width := u.mw.ClientBounds().Width
		if u.shorts.active && width > 0 && (width < compactShortsWidth) != u.shorts.compactBar.Visible() {
			u.shorts.arrange()
		}
		if width <= 0 || (width < compactReviewWidth) == u.compact {
			return
		}
		u.compact = width < compactReviewWidth
		u.listOpen = false
		u.arrangeReview()
	})
	return nil
}

func (u *desk) togglePreview() {
	if u.previewCancel != nil && !u.scrubbing {
		u.stopPreview()
		return
	}
	u.stopPreview()
	u.edit("preview", "")
}

func (u *desk) refreshInterval() {
	if u.interval == nil {
		return
	}
	if c := u.clip(); c != nil {
		u.overview.Invalidate()
		dur := math.Max(0, u.end.Value()-u.start.Value())
		u.interval.SetText(fmt.Sprintf(u.t("Início %s  ·  Pico %s  ·  Fim %s  (%s)  ·  %s", "Start %s  ·  Peak %s  ·  End %s  (%s)  ·  %s"),
			clockPrecise(u.start.Value()), clockPrecise(c.Peak),
			clockPrecise(u.end.Value()),
			formatClipDuration(dur),
			u.clipCategory.Text(),
		))
	} else {
		u.interval.SetText("")
	}
}

func (u *desk) showEditor(post bool) {
	u.postOpen = post
	selectTab(u.reviewTab, !post && !u.editing)
	selectTab(u.editTab, !post && u.editing)
	selectTab(u.postTab, post)
	u.overview.SetVisible(!post && !u.editing && len(u.visible) > 0)
	u.cutFields.SetVisible(u.editing && !post)
	u.transcriptBox.SetVisible(!post && !u.editing)
	u.interval.SetVisible(!post && !u.editing)
	u.editActions.SetVisible(post || u.editing)
	u.copyPostBtn.SetVisible(post)
	u.postFields.SetVisible(post)
	heading := u.t("Revisão do corte", "Clip review")
	if c := u.clip(); c != nil {
		if name := strings.TrimSpace(u.name.Text()); name != "" {
			heading = name
		}
		u.refreshInterval()
	}
	u.editorTitle.SetText(heading)
}

func (u *desk) pickVideo() { u.analysisDialog(u.source) }

func clock(s float64) string {
	n := int(s)
	if n < 0 {
		n = 0
	}
	return fmt.Sprintf("%02d:%02d:%02d", n/3600, (n/60)%60, n%60)
}

func (u *desk) clip() *Clip {
	if u.index < 0 || u.index >= len(u.visible) {
		return nil
	}
	realIdx := u.visible[u.index]
	if realIdx < 0 || realIdx >= len(u.project.Clips) {
		return nil
	}
	return &u.project.Clips[realIdx]
}

func (u *desk) nextPendingVisibleIndex(fromVisibleIdx int) int {
	nextVis := make([]int, 0, len(u.project.Clips))
	for i, c := range u.project.Clips {
		if clipHasCategory(c, u.filterCat) && clipHasStatus(c, u.filterStatus) {
			nextVis = append(nextVis, i)
		}
	}
	if len(nextVis) == 0 {
		return 0
	}
	if u.filterStatus == "pending" {
		if fromVisibleIdx < 0 {
			return 0
		}
		if fromVisibleIdx >= len(nextVis) {
			return len(nextVis) - 1
		}
		return fromVisibleIdx
	}
	for i := fromVisibleIdx + 1; i < len(nextVis); i++ {
		st := u.project.Clips[nextVis[i]].Status
		if st == "" || st == "pending" {
			return i
		}
	}
	for i := 0; i <= fromVisibleIdx && i < len(nextVis); i++ {
		st := u.project.Clips[nextVis[i]].Status
		if st == "" || st == "pending" {
			return i
		}
	}
	if fromVisibleIdx < 0 {
		return 0
	}
	if fromVisibleIdx >= len(nextVis) {
		return len(nextVis) - 1
	}
	return fromVisibleIdx
}

func (u *desk) isTextInputFocused() bool {
	focused := win.GetFocus()
	if focused == 0 {
		return false
	}
	parent := win.GetParent(focused)
	for _, w := range []walk.Widget{u.name, u.contextNote, u.description, u.hashtags, u.start, u.end} {
		if w == nil {
			continue
		}
		h := w.Handle()
		if h != 0 && (focused == h || parent == h) {
			return true
		}
	}
	return false
}

func (u *desk) handleReviewKey(key walk.Key) {
	if u.shorts.active || u.busy || u.restoring || u.clip() == nil || u.isTextInputFocused() {
		return
	}
	switch key {
	case walk.KeyA:
		u.advanceAfterEdit = true
		u.advanceFocusQueue = true
		u.edit("edit", "approved")
	case walk.KeyR, walk.KeyDelete:
		u.advanceAfterEdit = true
		u.advanceFocusQueue = true
		u.edit("edit", "rejected")
	case walk.KeySpace:
		if u.compact && u.listOpen {
			u.listOpen = false
			u.arrangeReview()
		}
		if u.previewCancel != nil {
			u.stopPreview()
		} else {
			u.edit("preview", "")
		}
	}
}

func (u *desk) bulkSetPending(targetStatus string) {
	if u.busy || u.restoring {
		return
	}
	ids := make([]string, 0, len(u.visible))
	for _, realIdx := range u.visible {
		c := u.project.Clips[realIdx]
		if c.Status == "" || c.Status == "pending" {
			ids = append(ids, c.ID)
		}
	}
	if len(ids) == 0 {
		return
	}
	var prompt string
	if targetStatus == "approved" {
		prompt = fmt.Sprintf(u.t("Aprovar %d corte(s) pendente(s) exibido(s)?", "Approve %d visible pending clip(s)?"), len(ids))
	} else {
		prompt = fmt.Sprintf(u.t("Rejeitar %d corte(s) pendente(s) exibido(s)?", "Reject %d visible pending clip(s)?"), len(ids))
	}
	if walk.MsgBox(u.mw, title, prompt, walk.MsgBoxYesNo|walk.MsgBoxIconQuestion) != walk.DlgCmdYes {
		return
	}
	u.operate(map[string]any{
		"action": "bulk_status",
		"ids":    ids,
		"status": targetStatus,
	})
}

func (u *desk) populate() {
	if u.building || u.queue == nil || u.status == nil {
		return
	}
	rows := make([]string, 0, len(u.project.Clips))
	u.visible = u.visible[:0]
	approved := 0
	approvedSec := 0.0
	for i, c := range u.project.Clips {
		if c.Status == "approved" {
			approved++
			approvedSec += math.Max(0, c.End-c.Start)
		}
		if !clipHasCategory(c, u.filterCat) || !clipHasStatus(c, u.filterStatus) {
			continue
		}
		state := u.t("Pendente", "Pending")
		if c.Status == "approved" {
			state = u.t("Aprovado", "Approved")
		} else if c.Status == "rejected" {
			state = u.t("Rejeitado", "Rejected")
		}
		catTag := u.categoryLabel(c.Category)
		u.visible = append(u.visible, i)
		rows = append(rows, fmt.Sprintf("%s · %s · [%s] %s · %s", clock(c.Start), formatClipDuration(c.End-c.Start), catTag, c.Name, state))
	}
	u.file.SetText(filepath.Base(u.project.Meta.Path))
	u.file.SetToolTipText(u.project.Meta.Path)
	if u.project.Meta.Path == "" {
		u.file.SetText(u.t("Área de importação", "Import workspace"))
	}
	u.queueTitle.SetText(fmt.Sprintf(u.t("DESTAQUES  /  %d", "HIGHLIGHTS  /  %d"), len(rows)))
	summary := fmt.Sprintf(u.t("Aprovados: %d · %s", "Approved: %d · %s"), approved, formatTotalDuration(approvedSec))
	if u.queueSummary != nil {
		u.queueSummary.SetText(summary)
	}
	idx := u.index
	u.populating = true
	_ = u.queue.SetModel(rows)
	if len(rows) > 0 {
		if idx < 0 || idx >= len(rows) {
			idx = 0
		}
		_ = u.queue.SetCurrentIndex(idx)
	}
	u.populating = false
	u.selectClip()
	if u.project.Project != "" {
		if len(rows) == 0 {
			u.status.SetText(u.t("Nenhum destaque nesta lista. Confira os filtros ou analise outro vídeo.", "No highlights in this list. Check the filters or analyze another video."))
			return
		}
		u.status.SetText(u.t("Espaço   Reproduzir      A   Aprovar e avançar      R   Rejeitar e avançar", "Space   Play      A   Approve and advance      R   Reject and advance"))
	}
}

func (u *desk) selectClip() {
	if u.building || u.populating || u.queue == nil || u.words == nil {
		return
	}
	u.stopPreview()
	u.index = u.queue.CurrentIndex()
	c := u.clip()
	old := u.bitmap
	u.bitmap = nil
	if c != nil {
		u.name.SetText(c.Name)
		_ = u.start.SetValue(c.Start)
		_ = u.end.SetValue(c.End)
		_ = u.clipCategory.SetCurrentIndex(categoryIndex(c.Category))
		u.contextNote.SetText(c.ContextNote)
		u.description.SetText(c.Description)
		u.hashtags.SetText(strings.Join(c.Hashtags, " "))
		u.words.SetText(c.Transcript)
		reason := fmt.Sprintf(u.t("Pico em %s   ·   Pontuação %.0f%%   ·   %s", "Peak at %s   ·   Score %.0f%%   ·   %s"), clock(c.Peak), 100*c.Score, u.categoryLabel(c.Category))
		if s := c.Reason[u.Lang]; s != "" {
			reason += "   ·   " + s
		}
		u.reason.SetText(reason)
		u.reason.SetToolTipText(reason)
		if c.Thumbnail != "" {
			f, err := os.Open(filepath.Join(cacheDir(), u.project.Project, "thumbs", c.Thumbnail))
			if err == nil {
				photo, err := jpeg.Decode(f)
				f.Close()
				if err == nil {
					if bmp, err := walk.NewBitmapFromImageForDPI(photo, 96); err == nil {
						u.bitmap = bmp
					}
				}
			}
		}
	} else {
		u.interval.SetText("")
		u.name.SetText("")
		_ = u.start.SetValue(0)
		_ = u.end.SetValue(0)
		_ = u.clipCategory.SetCurrentIndex(0)
		u.contextNote.SetText("")
		u.description.SetText("")
		u.hashtags.SetText("")
		u.words.SetText("")
		u.reason.SetText(u.t("A prévia aparece ao selecionar um destaque.", "Select a highlight to preview it."))
	}
	u.showEditor(u.postOpen)
	u.image.SetImage(u.bitmap)
	if old != nil {
		old.Dispose()
	}
	u.controls()
}

func (u *desk) controls() {
	idle := !u.busy && !u.restoring
	has := u.clip() != nil && idle
	review := u.project.Project != ""
	u.welcome.SetVisible(!review)
	u.nav.SetVisible(review)
	u.reviewArea.SetVisible(review && !u.shorts.active)
	u.shorts.root.SetVisible(review && u.shorts.active)
	u.shorts.root.SetEnabled(idle)
	u.shortTab.SetEnabled(idle)
	u.arrangeReview()
	u.load.SetVisible(review)
	u.welcomeLoad.SetEnabled(idle)
	u.reviewTab.SetEnabled(idle)
	u.editTab.SetEnabled(has)
	u.postTab.SetEnabled(has)
	u.export.SetVisible(review && !u.shorts.active)
	u.load.SetEnabled(idle)
	if u.prefsBtn != nil {
		u.prefsBtn.SetEnabled(idle)
	}
	u.queue.SetEnabled(idle)
	u.catFilter.SetEnabled(idle && review)
	if u.statusFilter != nil {
		u.statusFilter.SetEnabled(idle && review)
	}
	for _, w := range []walk.Widget{u.name, u.clipCategory, u.start, u.end, u.contextNote, u.description, u.hashtags, u.explore, u.preview, u.copyPostBtn, u.approve, u.reject, u.save} {
		w.SetEnabled(has)
	}
	eligible := false
	for _, c := range u.project.Clips {
		if c.Status != "rejected" {
			eligible = true
			break
		}
	}
	hasPending := false
	for _, realIdx := range u.visible {
		st := u.project.Clips[realIdx].Status
		if st == "" || st == "pending" {
			hasPending = true
			break
		}
	}
	if u.approveAllBtn != nil {
		u.approveAllBtn.SetEnabled(idle && hasPending)
	}
	if u.rejectAllBtn != nil {
		u.rejectAllBtn.SetEnabled(idle && hasPending)
	}
	u.export.SetEnabled(idle && eligible)
	u.stop.SetVisible(u.busy)
	u.progress.SetVisible(u.busy)
}

func (u *desk) copyPost() {
	c := u.clip()
	if c == nil {
		return
	}
	blocks := make([]string, 0, 4)
	if t := strings.TrimSpace(u.name.Text()); t != "" {
		blocks = append(blocks, t)
	}
	if d := strings.TrimSpace(u.description.Text()); d != "" {
		blocks = append(blocks, d)
	}
	if ctx := strings.TrimSpace(u.contextNote.Text()); ctx != "" {
		blocks = append(blocks, u.t("Contexto: ", "Context: ")+ctx)
	}
	if tags := strings.TrimSpace(u.hashtags.Text()); tags != "" {
		blocks = append(blocks, tags)
	}
	if len(blocks) == 0 {
		return
	}
	post := strings.Join(blocks, "\n\n")
	if err := walk.Clipboard().SetText(post); err != nil {
		u.error(err)
		return
	}
	u.status.SetText(u.t("Post copiado para a área de transferência!", "Post copied to clipboard!"))
}

func (u *desk) edit(action, status string) {
	c := u.clip()
	if c == nil {
		u.advanceAfterEdit = false
		u.advanceFocusQueue = false
		return
	}
	a, b := u.start.Value(), u.end.Value()
	if a > c.Peak || b <= c.Peak || b > u.project.Meta.Duration+.0001 || strings.TrimSpace(u.name.Text()) == "" {
		u.advanceAfterEdit = false
		u.advanceFocusQueue = false
		u.error(errors.New(u.t("Preencha o nome e mantenha o pico entre o início e o fim do vídeo.", "Enter a name and keep the peak inside the clip and the clip inside the video.")))
		return
	}
	if status == "" {
		status = c.Status
	}
	catID := "funny"
	if idx := u.clipCategory.CurrentIndex(); idx >= 0 && idx < len(clipCategories) {
		catID = clipCategories[idx].id
	}
	req := map[string]any{
		"action":       action,
		"id":           c.ID,
		"start":        a,
		"end":          b,
		"name":         u.name.Text(),
		"status":       status,
		"category":     catID,
		"context_note": u.contextNote.Text(),
		"description":  u.description.Text(),
		"hashtags":     u.hashtags.Text(),
	}
	if action == "preview" {
		// Provide 5 seconds of padding around the clip so the preview player can seek -5s/+5s and mark start/end.
		req["preview_start"] = math.Max(0, a-5)
		req["preview_end"] = math.Min(u.project.Meta.Duration, b+5)
	}
	u.operate(req)
}
