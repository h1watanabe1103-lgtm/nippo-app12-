import Link from "next/link";
import AppNavigation from "@/components/app-navigation";
import MonthlySummaryExport from "@/components/monthly-summary-export";
import { getFastApiData } from "@/lib/fastapi-server";
import { fastApiUrl } from "@/lib/fastapi-client";

export const dynamic = "force-dynamic";

type SearchParams = {
  userId?: string;
};

type Employee = {
  id: number;
  name: string;
};

type ReportRow = {
  targetDate: string;
  hasDailyReport: number;
  hasBusinessPlan: number;
  reflection: string;
};

export default async function DailyReportListPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const userResult = await getFastApiData<{ users: Employee[] }>("/users");
  const employees = userResult.users;

  const requestedUserId = Number(params.userId);
  const selectedUser = employees.find((employee) => employee.id === requestedUserId) ?? employees[0];

  type ApiReportRow = {
    target_date: string;
    reflection: string;
    report_status: string;
    plan_status: string;
    late_early_out_minutes: number;
    early_minutes: number;
    overtime_minutes: number;
    item_count: number;
  };

  const apiReportResult = selectedUser
    ? await getFastApiData<{ reports: ApiReportRow[] }>(`/reports?userId=${selectedUser.id}`)
    : { reports: [] };

  const reports: ReportRow[] = apiReportResult.reports.map((report) => ({
    targetDate: report.target_date,
    hasDailyReport: (
      ["saved", "submitted"].includes(report.report_status) ||
      Number(report.item_count) > 0 ||
      Boolean(report.reflection) ||
      Number(report.late_early_out_minutes) !== 0 ||
      Number(report.early_minutes) !== 0 ||
      Number(report.overtime_minutes) !== 0
    ) ? 1 : 0,
    hasBusinessPlan: report.plan_status === "saved" ? 1 : 0,
    reflection: report.reflection ?? "",
  }));

  const userQuery = selectedUser ? `?userId=${selectedUser.id}` : "";
  const savedReportCount = reports.filter((report) => report.hasDailyReport === 1).length;
  const savedPlanCount = reports.filter((report) => report.hasBusinessPlan === 1).length;
  const latestRecordDate = reports[0]?.targetDate;

  const savedReportCount = reports.filter((report) => report.hasDailyReport === 1).length;
  const savedPlanCount = reports.filter((report) => report.hasBusinessPlan === 1).length;
  const latestRecordDate = reports[0]?.targetDate;

  return (
    <main className="app-page min-h-screen bg-slate-50 p-6 text-slate-900 sm:p-8">
      <AppNavigation activePage="list" userId={selectedUser?.id} />
      <div className="mx-auto max-w-6xl">
        <header className="dashboard-hero mb-7">
          <div className="dashboard-hero-copy">
            <p className="app-page-eyebrow">REPORT MANAGEMENT</p>
            <h1>日報・業務計画書一覧</h1>
            <p>毎日の作業記録と、これからの業務予定をまとめて管理できます。</p>
          </div>
          {selectedUser && (
            <div className="dashboard-user-pill">
              <span className="dashboard-user-avatar" aria-hidden="true">{selectedUser.name.slice(0, 1)}</span>
              <span className="dashboard-user-copy">
                <small>現在の表示社員</small>
                <strong>{selectedUser.name}</strong>
              </span>
            </div>
          )}
        </header>

        <section className="dashboard-filter-section mb-6 rounded-xl border bg-white p-5">
          <div className="dashboard-filter-heading">
            <div>
              <p className="app-page-eyebrow">WORKSPACE</p>
              <h2>表示する社員</h2>
            </div>
            <span className="dashboard-filter-note">表示対象を切り替え</span>
          </div>
          <form action="/" method="get" className="flex flex-wrap items-end gap-3">
            <label className="min-w-56 flex-1 text-sm font-semibold">
              利用する社員を選択
              <select name="userId" defaultValue={selectedUser?.id ?? ""} required
                className="mt-1 block w-full rounded-lg border bg-white p-2.5 font-normal">
                {employees.map((employee) => (
                  <option key={employee.id} value={employee.id}>{employee.name}</option>
                ))}
              </select>
            </label>
            <button type="submit" className="dashboard-filter-button rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white">
              表示を切り替える
              <span aria-hidden="true">→</span>
            </button>
          </form>
          {selectedUser && (
            <p className="mt-3 text-sm text-slate-600">
              表示中：<span className="font-semibold text-slate-900">{selectedUser.name}</span> の日報・業務計画書
            </p>
          )}
          <p className="mt-1 text-xs text-slate-500">
            名前の追加・変更は「名前の設定・管理」から行えます。現在はログイン認証や社員ごとのアクセス制限はありません。
          </p>
        </section>

        {selectedUser && (
          <div className="dashboard-overview-grid mb-6" role="group" aria-label="保存状況の概要">
            <article className="dashboard-stat-card">
              <span className="dashboard-stat-icon is-blue" aria-hidden="true">日</span>
              <div>
                <p>日報保存済み</p>
                <strong>{savedReportCount}<small>件</small></strong>
              </div>
            </article>
            <article className="dashboard-stat-card">
              <span className="dashboard-stat-icon is-violet" aria-hidden="true">予</span>
              <div>
                <p>業務計画書保存済み</p>
                <strong>{savedPlanCount}<small>件</small></strong>
              </div>
            </article>
            <article className="dashboard-stat-card">
              <span className="dashboard-stat-icon is-slate" aria-hidden="true">▦</span>
              <div>
                <p>記録がある日</p>
                <strong>{reports.length}<small>日</small></strong>
                <span className="dashboard-stat-foot">
                  {latestRecordDate ? `最新：${latestRecordDate}` : "まだ記録はありません"}
                </span>
              </div>
            </article>
          </div>
        )}

        {selectedUser && (
          <section className="home-create-section mb-6 rounded-xl border bg-white p-5" aria-labelledby="home-create-title">
            <div className="home-create-heading">
              <div>
                <p className="app-page-eyebrow">QUICK ACTIONS</p>
                <h2 id="home-create-title">新しく作成する</h2>
                <p className="mt-1 text-sm text-slate-500">
                  {selectedUser.name} さんの書類を作成します。作りたいものを選択してください。
                </p>
              </div>
              <span className="home-create-target">作成対象：{selectedUser.name}</span>
            </div>

            <div className="home-create-grid">
              <Link href={`/reports/new${userQuery}`} className="home-create-card">
                <span className="home-create-icon" aria-hidden="true">日</span>
                <span className="home-create-copy">
                  <span className="home-create-label">DAILY REPORT</span>
                  <strong>作業日報を作成</strong>
                  <span className="home-create-description">その日の作業時間や作業内容を記録します。</span>
                </span>
                <span className="home-create-arrow" aria-hidden="true">→</span>
              </Link>

              <Link href={`/plans${userQuery}`} className="home-create-card">
                <span className="home-create-icon" aria-hidden="true">予</span>
                <span className="home-create-copy">
                  <span className="home-create-label">BUSINESS PLAN</span>
                  <strong>業務計画書を作成</strong>
                  <span className="home-create-description">これから行う業務や予定を登録します。</span>
                </span>
                <span className="home-create-arrow" aria-hidden="true">→</span>
              </Link>
            </div>
          </section>
        )}

        <MonthlySummaryExport />

        <section className="dashboard-history-section overflow-hidden rounded-xl border bg-white">
          <div className="dashboard-history-heading">
            <div>
              <p className="app-page-eyebrow">HISTORY</p>
              <h2>日報・業務計画書の履歴</h2>
              <p>過去の記録を開いて編集したり、Excelで出力したりできます。</p>
            </div>
            <span className="dashboard-history-count">{reports.length}日分</span>
          </div>
          <div className="overflow-x-auto">
          <table className="dashboard-table w-full min-w-[760px] text-left text-sm">
            <thead className="bg-slate-100">
              <tr>
                <th className="p-4">日付</th>
                <th className="p-4">作業日報</th>
                <th className="p-4">業務計画書</th>
                <th className="p-4">所感</th>
                <th className="p-4">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {!selectedUser || reports.length === 0 ? (
                <tr><td colSpan={5} className="p-8 text-center text-slate-500">この社員の日報・業務計画書はまだありません。</td></tr>
              ) : reports.map((report) => (
                <tr key={report.targetDate}>
                  <td className="whitespace-nowrap p-4 font-semibold">{report.targetDate}</td>
                  <td className="p-4">
                    <span className={`dashboard-status ${report.hasDailyReport ? "is-saved" : "is-empty"}`}>
                      <span aria-hidden="true" />
                      {report.hasDailyReport ? "保存済み" : "未作成"}
                    </span>
                    <div className="mt-1">
                      <Link href={`/reports/new?date=${encodeURIComponent(report.targetDate)}&userId=${selectedUser.id}`}
                        className="dashboard-row-link">
                        {report.hasDailyReport ? "開いて編集" : "作成する"}
                      </Link>
                    </div>
                  </td>
                  <td className="p-4">
                    <span className={`dashboard-status ${report.hasBusinessPlan ? "is-saved" : "is-empty"}`}>
                      <span aria-hidden="true" />
                      {report.hasBusinessPlan ? "保存済み" : "未作成"}
                    </span>
                    <div className="mt-1">
                      <Link href={`/plans?date=${encodeURIComponent(report.targetDate)}&userId=${selectedUser.id}`}
                        className="dashboard-row-link">
                        {report.hasBusinessPlan ? "開いて編集" : "作成する"}
                      </Link>
                    </div>
                  </td>
                  <td className="max-w-xs truncate p-4 text-slate-600">{report.reflection}</td>
                  <td className="p-4">
                    <div className="flex flex-col items-start gap-2">
                      <a href={fastApiUrl(`/print/report?date=${encodeURIComponent(report.targetDate)}&userId=${selectedUser.id}`)}
                        className="dashboard-row-link">
                        2シートをExcel出力
                      </a>
                      {report.hasDailyReport && (
                        <Link href={`/reports/new?copyFrom=${encodeURIComponent(report.targetDate)}&userId=${selectedUser.id}`}
                          className="dashboard-row-link is-secondary">
                          複製して新しい日報を作成
                        </Link>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </section>
      </div>
    </main>
  );
}
