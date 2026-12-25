import { useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { MotionConfig } from 'motion/react';
import { AuthGate } from './features/auth/AuthGate';
import { BookLayout, useBookContext } from './features/book/BookLayout';
import { CharacterDetailPage } from './features/codex/CharacterDetailPage';
import { CharactersPage } from './features/codex/CharactersPage';
import { LibraryPage } from './features/library/LibraryPage';
import { ReaderPage } from './features/reader/ReaderPage';
import { RecapPage } from './features/recap/RecapPage';
import { ThemeProvider } from './hooks/useTheme';
import { I18nProvider } from './i18n/I18nContext';

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    if (pathname.includes('/read/')) return;
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, [pathname]);
  return null;
}

function BookIndexRedirect() {
  const { bookId, activeChapter } = useBookContext();
  if (!activeChapter) {
    return <ReaderPage />;
  }
  return (
    <Navigate
      to={`/books/${encodeURIComponent(bookId)}/read/${encodeURIComponent(activeChapter.id)}`}
      replace
    />
  );
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <ThemeProvider>
        <I18nProvider>
          <AuthGate>
            <BrowserRouter>
              <ScrollToTop />
              <Routes>
                <Route path="/" element={<LibraryPage />} />
                <Route path="/books/:bookId" element={<BookLayout />}>
                  <Route index element={<BookIndexRedirect />} />
                  <Route path="read/:chapterId" element={<ReaderPage />} />
                  <Route path="characters" element={<CharactersPage />} />
                  <Route path="characters/:charId" element={<CharacterDetailPage />} />
                  <Route path="recap" element={<RecapPage />} />
                </Route>
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </BrowserRouter>
          </AuthGate>
        </I18nProvider>
      </ThemeProvider>
    </MotionConfig>
  );
}
