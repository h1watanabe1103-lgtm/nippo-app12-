import { getFastApiData } from "@/lib/fastapi-server";
import { WORK_CATEGORIES, type UserOption } from "@/types/daily-report";
import DailyReportForm from "./report-form";

export const dynamic = "force-dynamic";

type SearchParams = {
  date?: string;
  userId?: string;
  copyFrom?: string;
};

export default async function NewDailyReportPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const userResult = await getFastApiData<{ users: UserOption[] }>("/users");
  const users = userResult.users;

  const copyFrom = params.copyFrom && /^\d{4}-\d{2}-\d{2}$/.test(params.copyFrom)
    ? params.copyFrom
    : undefined;
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tokyo" }).format(new Date());
  const initialDate = copyFrom
    ? today
    : params.date && /^\d{4}-\d{2}-\d{2}$/.test(params.date)
      ? params.date
      : today;
  const requestedUserId = Number(params.userId);
  const initialUserId = users.some((user) => user.id === requestedUserId)
    ? requestedUserId
    : users[0]?.id;

  let initialCategories: string[] = [...WORK_CATEGORIES];
  if (initialUserId !== undefined) {
    const categoryResult = await getFastApiData<{ categories: string[] }>(
      `/work-categories?userId=${initialUserId}`,
    );
    initialCategories = categoryResult.categories;
  }

  return (
    <DailyReportForm
      users={users}
      initialDate={initialDate}
      initialUserId={initialUserId}
      initialCategories={initialCategories}
      copyFrom={copyFrom}
    />
  );
}
