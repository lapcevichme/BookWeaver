import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';

interface HorizontalChipRailProps {
  children: ReactNode;
}

export function HorizontalChipRail({ children }: HorizontalChipRailProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [hasOverflow, setHasOverflow] = useState(false);
  const [canLeft, setCanLeft] = useState(false);
  const [canRight, setCanRight] = useState(false);

  const updateScrollState = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const overflow = el.scrollWidth > el.clientWidth + 2;
    setHasOverflow(overflow);
    setCanLeft(overflow && el.scrollLeft > 2);
    setCanRight(overflow && el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;

    updateScrollState();
    const ro = new ResizeObserver(updateScrollState);
    ro.observe(el);

    const handleWheel = (e: WheelEvent) => {
      if (el.scrollWidth <= el.clientWidth + 2) return;
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
        e.preventDefault();
        el.scrollLeft += e.deltaY;
      }
    };

    el.addEventListener('wheel', handleWheel, { passive: false });
    return () => {
      ro.disconnect();
      el.removeEventListener('wheel', handleWheel);
    };
  }, [updateScrollState, children]);

  const scrollByAmount = (delta: number) => {
    scrollRef.current?.scrollBy({ left: delta, behavior: 'smooth' });
  };

  let maskImage: string | undefined;
  if (canLeft && canRight) {
    maskImage = 'linear-gradient(to right, transparent, black 20px, black calc(100% - 20px), transparent)';
  } else if (canLeft) {
    maskImage = 'linear-gradient(to right, transparent, black 20px)';
  } else if (canRight) {
    maskImage = 'linear-gradient(to right, black calc(100% - 20px), transparent)';
  }

  const maskStyle: CSSProperties | undefined = maskImage
    ? { maskImage, WebkitMaskImage: maskImage }
    : undefined;

  return (
    <div className="flex min-w-0 flex-1 items-center gap-1.5">
      {hasOverflow && (
        <button
          type="button"
          disabled={!canLeft}
          onClick={() => scrollByAmount(-220)}
          aria-label="Scroll left"
          className="hidden h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-full bg-surface-container-high text-on-surface transition-all duration-150 hover:bg-secondary-container hover:text-on-secondary-container disabled:pointer-events-none disabled:opacity-25 sm:flex"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
      )}

      <div
        ref={scrollRef}
        onScroll={updateScrollState}
        style={maskStyle}
        className="no-scrollbar flex min-w-0 flex-1 items-center gap-2 overflow-x-auto overflow-y-hidden py-0.5"
      >
        {children}
      </div>

      {hasOverflow && (
        <button
          type="button"
          disabled={!canRight}
          onClick={() => scrollByAmount(220)}
          aria-label="Scroll right"
          className="hidden h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-full bg-surface-container-high text-on-surface transition-all duration-150 hover:bg-secondary-container hover:text-on-secondary-container disabled:pointer-events-none disabled:opacity-25 sm:flex"
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
