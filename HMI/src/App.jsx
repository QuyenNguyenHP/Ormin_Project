import { Suspense, useEffect } from "react";
import { Navigate, Route, Routes, useLocation, useNavigationType } from "react-router-dom";
import { findRoute, routes } from "./routes";

const PageFallback = () => <div className="min-h-screen w-full bg-[#101828]" />;

function App() {
  const action = useNavigationType();
  const { pathname } = useLocation();

  useEffect(() => {
    if (action !== "POP") {
      window.scrollTo(0, 0);
    }
  }, [action, pathname]);

  useEffect(() => {
    const route = findRoute(pathname);
    document.title = route.title;
    const metaDescription = document.querySelector('head > meta[name="description"]');
    if (metaDescription) {
      metaDescription.content = route.description;
    }
  }, [pathname]);

  return (
    <Suspense fallback={<PageFallback />}>
      <Routes>
        {routes.map((route) => (
          <Route key={route.path} path={route.path} element={route.element} />
        ))}
        {routes.flatMap((route) =>
          (route.aliases ?? []).map((alias) => (
            <Route key={alias} path={alias} element={<Navigate to={route.path} replace />} />
          ))
        )}
      </Routes>
    </Suspense>
  );
}

export default App;
