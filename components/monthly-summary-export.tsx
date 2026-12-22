"use client";

import { useState } from "react";

function getCurrentMonth() {
  const value = new Intl.DateTimeFormat("sv-SE", {
    year: "numeric",
    month: "2-digit",
    timeZone: "Asia/Tokyo",
  }).format(new Date());

  return value.slice(0, 7);
}

export default function MonthlySummaryExport() {
  const [month, setMonth] = useState(getCurrentMonth);
  const [isExporting, setIsExporting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  async function handleExport() {
    setIsExporting(true);
    setErrorMessage("");
    setSuccessMessage("");

    try {
      const apiBase = (
        process.env.NEXT_PUBLIC_FASTAPI_URL ?? "http://127.0.0.1:8000"
      ).replace(/\/$/, "");

      const response = await fetch(
        apiBase + "/reports/monthly-summary/export?" +
          new URLSearchParams({ month }),
      );

      if (!response.ok) {
        let message = "月次集計の出力に失敗しました。";

        try {
          const result = await response.json();
          if (typeof result.detail === "string") {
            message = result.detail;
          } else if (typeof result.error === "string") {
            message = result.error;
          }
        } catch {
          // エラー内容がJSONでない場合は、上のメッセージを使用します。
        }

        throw new Error(message);
      }

      const fileBlob = await response.blob();
      const objectUrl = window.URL.createObjectURL(fileBlob);
      const link = document.createElement("a");

      link.href = objectUrl;
      link.download = month.replace("-", "") + "月次集計.xlsx";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(objectUrl);

      setSuccessMessage("月次集計を出力しました。");
    } catch (error) {
      if (error instanceof TypeError) {
        setErrorMessage(
          "FastAPIに接続できません。Python側のAPIを起動してから、もう一度お試しください。",
        );
      } else if (error instanceof Error) {
        setErrorMessage(error.message);
      } else {
        setErrorMessage("月次集計の出力に失敗しました。");
      }
    } finally {
      setIsExporting(false);
    }
  }

  return (
    <section
      className="mb-6 rounded-xl border bg-white p-5"
      aria-labelledby="monthly-summary-title"
    >
      <div className="mb-4">
        <p className="app-page-eyebrow">MONTHLY SUMMARY</p>
        <h2 id="monthly-summary-title" className="text-lg font-semibold">
          月次集計
        </h2>
        <p className="mt-1 text-sm text-slate-500">
          指定した月の全社員の作業時間を、社員別・作業分類別に集計します。
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-48 text-sm font-semibold">
          集計する月
          <input
            type="month"
            value={month}
            onChange={(event) => {
              setMonth(event.target.value);
              setErrorMessage("");
              setSuccessMessage("");
            }}
            className="mt-1 block rounded-lg border bg-white px-3 py-2.5 font-normal"
          />
        </label>

        <button
          type="button"
          onClick={handleExport}
          disabled={!month || isExporting}
          className="rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isExporting ? "集計中..." : "月次集計を出力"}
        </button>
      </div>

      {errorMessage && (
        <p className="mt-3 text-sm text-red-600" role="alert">
          {errorMessage}
        </p>
      )}

      {successMessage && (
        <p className="mt-3 text-sm text-green-700" role="status">
          {successMessage}
        </p>
      )}
    </section>
  );
}
