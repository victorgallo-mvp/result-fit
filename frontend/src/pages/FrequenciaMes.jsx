import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { attendancesApi } from '@/api/attendances'
import { avatarColor, RITMO, taxaMes, ritmoStatus } from '@/lib/utils'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { studentsApi } from '@/api/students'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { format, getDaysInMonth, getDay } from 'date-fns'
import { ptBR } from 'date-fns/locale'
import { BackButton } from '@/components/BackButton'

export default function FrequenciaMes() {
  const today = new Date()
  const [year, setYear]   = useState(today.getFullYear())
  const [month, setMonth] = useState(today.getMonth() + 1)

  const [selected, setSelected] = useState(null)

  const monthStr = `${year}-${String(month).padStart(2, '0')}`
  const isCurrentMonth = year === today.getFullYear() && month === today.getMonth() + 1
  const label = format(new Date(year, month - 1, 1), 'MMMM yyyy', { locale: ptBR })

  const { data: raw = [], isLoading } = useQuery({
    queryKey: ['frequencia-mes', monthStr],
    queryFn: () => attendancesApi.monthList(monthStr),
  })

  const students = [...raw].sort((a, b) => {
    // mesma conta do percentual mostrado: quem mais usou o plano no topo
    const ra = a.expected > 0 ? a.attended / a.expected : 0
    const rb = b.expected > 0 ? b.attended / b.expected : 0
    return rb - ra || a.name.localeCompare(b.name)
  })

  const prevMonth = () => {
    if (month === 1) { setYear(y => y - 1); setMonth(12) }
    else setMonth(m => m - 1)
  }
  const nextMonth = () => {
    if (isCurrentMonth) return
    if (month === 12) { setYear(y => y + 1); setMonth(1) }
    else setMonth(m => m + 1)
  }

  return (
    <div className="px-4 pt-12 pb-6">
      <BackButton />
      <h1 className="text-2xl font-extrabold text-primary mb-5">Presença</h1>

      {/* Month nav */}
      <div className="flex items-center justify-between bg-white border border-border rounded-2xl px-4 py-3 mb-4 shadow-sm">
        <button onClick={prevMonth} className="p-1.5 rounded-xl hover:bg-raised text-muted">
          <ChevronLeft size={18} />
        </button>
        <p className="font-bold text-primary capitalize">{label}</p>
        <button onClick={nextMonth} disabled={isCurrentMonth} className="p-1.5 rounded-xl hover:bg-raised text-muted disabled:opacity-30">
          <ChevronRight size={18} />
        </button>
      </div>

      {/* Legenda: o percentual é sobre o mês; a cor é o ritmo */}
      <div className="flex flex-wrap gap-x-3 gap-y-1 px-1 mb-3">
        {Object.values(RITMO).map(r => (
          <span key={r.label} className="flex items-center gap-1.5 text-xs text-muted">
            <span className={`w-2 h-2 rounded-full ${r.dot}`} />{r.label}
          </span>
        ))}
      </div>

      {isLoading && (
        <div className="space-y-2">
          {[1, 2, 3, 4, 5].map(i => (
            <div key={i} className="h-14 rounded-2xl bg-white border border-border animate-pulse" />
          ))}
        </div>
      )}

      {!isLoading && (
        <div className="bg-white border border-border rounded-2xl overflow-hidden shadow-sm">
          {students.length === 0 && (
            <p className="p-6 text-center text-sm text-muted">Nenhum aluno ativo</p>
          )}
          {students.map((s, i) => {
            const rate = taxaMes(s)
            const rateColor = RITMO[ritmoStatus(s)].text

            return (
              <button
                type="button"
                key={s.id}
                onClick={() => setSelected(s)}
                className={`w-full text-left flex items-center gap-3 px-4 py-3.5 active:bg-raised transition-colors ${i < students.length - 1 ? 'border-b border-border' : ''}`}
              >
                {/* Rank */}
                <span className="text-xs font-bold text-muted w-4 text-center flex-shrink-0">{i + 1}</span>

                {/* Avatar */}
                <div
                  className="w-8 h-8 rounded-full flex items-center justify-center text-white font-bold text-xs flex-shrink-0"
                  style={{ backgroundColor: avatarColor(s.name) }}
                >
                  {s.name[0]}
                </div>

                {/* Name */}
                <p className="flex-1 text-sm font-semibold text-primary truncate">{s.name}</p>

                {/* Stats */}
                <div className="flex items-center gap-3 flex-shrink-0">
                  <span className="text-sm text-muted">{s.attended}/{s.expected}</span>
                  <span className={`text-sm font-bold w-11 text-right ${rateColor}`}>{rate}%</span>
                </div>
              </button>
            )
          })}
        </div>
      )}

      <PresencasDoAluno
        student={selected}
        year={year}
        month={month}
        monthStr={monthStr}
        label={label}
        onClose={() => setSelected(null)}
      />
    </div>
  )
}

/* Só conferência: plano do aluno e os dias em que veio no mês da tela. */
function PresencasDoAluno({ student, year, month, monthStr, label, onClose }) {
  const { data: attendances = [], isLoading } = useQuery({
    queryKey: ['student-attendances', student?.id, monthStr],
    queryFn: () => studentsApi.attendances(student.id, monthStr),
    enabled: Boolean(student),
  })

  const today = new Date()
  const todayStr = format(today, 'yyyy-MM-dd')
  const dias = attendances.map(a => a.date?.slice(0, 10)).filter(Boolean).sort()
  const presentes = new Set(dias)
  const daysInMonth = getDaysInMonth(new Date(year, month - 1))
  const firstDow = getDay(new Date(year, month - 1, 1)) // 0 = domingo
  const freq = student?.weekly_frequency ?? 3

  return (
    <Dialog open={Boolean(student)} onOpenChange={open => { if (!open) onClose() }}>
      <DialogContent title={student?.name ?? ''} aria-describedby={undefined}>
        {student && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2">
              <div className="bg-raised rounded-2xl p-3">
                <p className="text-xs text-muted font-semibold uppercase tracking-wider mb-1">Plano</p>
                <p className="text-primary font-bold">{freq}x por semana</p>
                <p className="text-xs text-muted">{student.expected} treinos no mês</p>
              </div>
              <div className="bg-raised rounded-2xl p-3">
                <p className="text-xs text-muted font-semibold uppercase tracking-wider mb-1 capitalize">{label}</p>
                <p className="text-primary font-bold">
                  {isLoading ? '—' : `${dias.length} ${dias.length === 1 ? 'presença' : 'presenças'}`}
                </p>
                <p className={`text-xs font-bold ${RITMO[ritmoStatus(student)].text}`}>
                  {taxaMes(student)}% do mês · {RITMO[ritmoStatus(student)].label}
                </p>
              </div>
            </div>

            <div>
              <div className="grid grid-cols-7 mb-2">
                {['D', 'S', 'T', 'Q', 'Q', 'S', 'S'].map((d, i) => (
                  <p key={i} className="text-center text-xs text-muted font-semibold">{d}</p>
                ))}
              </div>
              <div className={`grid grid-cols-7 gap-y-1 ${isLoading ? 'opacity-40' : ''}`}>
                {Array.from({ length: firstDow }).map((_, i) => <div key={`e${i}`} />)}
                {Array.from({ length: daysInMonth }).map((_, i) => {
                  const day = i + 1
                  const dateStr = `${monthStr}-${String(day).padStart(2, '0')}`
                  const veio = presentes.has(dateStr)
                  const futuro = dateStr > todayStr
                  return (
                    <div
                      key={day}
                      className={`
                        aspect-square flex items-center justify-center rounded-lg text-xs font-semibold mx-0.5
                        ${veio ? 'bg-accent text-white' : futuro ? 'text-muted/30' : 'text-muted/50'}
                        ${dateStr === todayStr ? 'ring-2 ring-accent/60' : ''}
                      `}
                    >
                      {day}
                    </div>
                  )
                })}
              </div>
            </div>

            {!isLoading && dias.length === 0 && (
              <p className="text-center text-sm text-muted pb-2">Nenhuma presença neste mês</p>
            )}
            {dias.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-3 border-t border-border">
                {dias.map(d => (
                  <span key={d} className="px-2.5 py-1 rounded-lg bg-accent/10 text-accent text-xs font-bold capitalize">
                    {format(new Date(`${d}T00:00:00`), "EEE dd/MM", { locale: ptBR })}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
