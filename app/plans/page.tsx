import { getFastApiData } from "@/lib/fastapi-server";
import type { BusinessPlanUser } from "@/types/business-plan";
import BusinessPlanForm from "./plan-form";

export const dynamic = "force-dynamic";

type SearchParams = {
  date?: string;
  userId?: string;
};

export default async function BusinessPlanPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const userResult = await getFastApiData<{ users: BusinessPlanUser[] }>("/users");
  const users = userResult.users;

  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tokyo" }).format(new Date());
  const initialDate = params.date && /^\d{4}-\d{2}-\d{2}$/.test(params.date) ? params.date : today;
  const requestedUserId = Number(params.userId);
  const initialUserId = users.some((user) => user.id === requestedUserId)
    ? requestedUserId
    : users[0]?.id;

  return <BusinessPlanForm users={users} initialDate={initialDate} initialUserId={initialUserId} />;
}
