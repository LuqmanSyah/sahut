import {
  index,
  layout,
  type RouteConfig,
  route,
} from "@react-router/dev/routes";

export default [
  route("login", "routes/login.tsx"),
  route("keluar", "routes/logout.tsx"),
  layout("routes/admin.tsx", [
    index("routes/queue.tsx"),
    route("percakapan/:id", "routes/conversation.tsx"),
    route("pertanyaan", "routes/questions.tsx"),
    route("pertanyaan/:id", "routes/question.tsx"),
    route("dokumen", "routes/documents.tsx"),
    route("*", "routes/missing.tsx"),
  ]),
] satisfies RouteConfig;
