/** @jsxImportSource react */
import { renderToStaticMarkup } from "react-dom/server"
import { Button } from "./button"
import { Badge } from "./badge"
import { LoadingBar } from "./loading"
import { StatusPill } from "./status-pill"
import { Alert, AlertTitle, AlertDescription } from "./alert"
import { KpiStat } from "./kpi-stat"
import { Card, CardHeader, CardTitle, CardDescription, CardAction, CardContent, CardFooter } from "./card"
import { SectionHeader } from "./section-header"
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "./table"
import { EmptyState } from "./empty-state"
import { Input, Textarea } from "./input"
import { Progress } from "./progress"
import { Separator } from "./separator"

const rows: string[] = []
const push = element => rows.push(renderToStaticMarkup(element))
const sample = "Test <a> \"ok\" & 'Δ'"
const custom = 'mark "red"'
for (const variant of ["default", "solid", "secondary", "outline", "ghost", "destructive", "link"])
  for (const size of ["sm", "default", "lg", "icon"])
    for (const loading of [true, false])
      for (const disabled of [true, false])
        push(<Button variant={variant} size={size} loading={loading} disabled={disabled}
          className={custom} aria-label={sample}>{sample}</Button>)
for (const variant of ["default", "secondary", "outline", "success", "warning", "destructive", "muted"])
  push(<Badge variant={variant} className={custom}>{sample}</Badge>)
for (const loading of [true, false])
  for (const placement of ["inline", "page"])
    for (const label of [undefined, "", sample])
      push(<LoadingBar loading={loading} placement={placement} label={label}/>)
for (const status of [undefined, "", "ok", "failed", "needs_input", "running", "cancelled", "skipped", "SUCCEEDED_WITH_FAILURES", "unknown_case", "constructor", sample])
  for (const withDot of [true, false])
    for (const label of [undefined, "", sample])
      push(<StatusPill status={status} label={label} withDot={withDot} className={custom}/>)
for (const variant of ["default", "success", "warning", "destructive"])
  push(<Alert variant={variant} className={custom}><AlertTitle>Build</AlertTitle><AlertDescription>{sample}</AlertDescription></Alert>)
for (const hint of [undefined, "", "0", sample]) push(<KpiStat label="Tests" value="0" hint={hint}/>)
push(<Card className={custom}><CardHeader><CardTitle>Run</CardTitle><CardDescription>{sample}</CardDescription><CardAction><Badge>2</Badge></CardAction></CardHeader><CardContent>{sample}</CardContent><CardFooter>Done</CardFooter></Card>)
push(<SectionHeader title={sample} eyebrow="Run" actions={<Button>Show</Button>}>All checks</SectionHeader>)
push(<EmptyState icon="?" title={sample} description="None" action={<Button>Show</Button>}>No runs</EmptyState>)
push(<EmptyState/>)
for (const variant of ["card", "plain"])
  push(<Table variant={variant}><TableCaption>Checks</TableCaption><TableHeader><TableRow><TableHead>Name</TableHead></TableRow></TableHeader><TableBody><TableRow className={custom}><TableCell>{sample}</TableCell></TableRow></TableBody></Table>)
push(<Input/>)
push(<Input type="search" aria-label="Find" placeholder="Filter" disabled defaultValue={sample}/>)
for (const code of [true, false])
  for (const value of ["", sample, "\nlet x = 1\n", "</textarea>"])
    push(<Textarea code={code} aria-label="Log" defaultValue={value}/>)
for (const decorative of [true, false])
  for (const orientation of ["horizontal","vertical"])
    push(<Separator orientation={orientation} decorative={decorative}/>)
for (const max of [undefined, -1, 0, 1, 3, 4, 100, 123.5, Infinity])
  for (const value of [undefined, -1, 0, 0.125, 1, 2, 3, 5, 99.5, 250, NaN, Infinity])
    push(<Progress value={value} max={max} aria-label="Checks" className={custom}/>)
console.log(JSON.stringify(rows))
