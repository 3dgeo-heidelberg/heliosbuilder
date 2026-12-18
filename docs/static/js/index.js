// Pause demo videos when they leave view; playback starts only via the controls.
function setupVideoCarouselPause() {
    const carouselVideos = document.querySelectorAll('.results-carousel video');
    
    if (carouselVideos.length === 0) return;
    
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (!entry.isIntersecting || entry.intersectionRatio < 0.5) {
                entry.target.pause();
            }
        });
    }, {
        threshold: 0.5 // Trigger when 50% of the video is visible
    });
    
    carouselVideos.forEach(video => {
        observer.observe(video);
    });
}

document.addEventListener('DOMContentLoaded', function() {
    const carousel = document.querySelector('#demo-videos .results-carousel');
    const demos = carousel
        ? Array.from(carousel.querySelectorAll('[data-demo]'), slide => slide.dataset.demo)
        : [];
    const [demoCarousel] = bulmaCarousel.attach(carousel ? [carousel] : [], {
        slidesToScroll: 1,
        slidesToShow: 1,
        loop: true,
        autoplay: false,
    });
    if (!demoCarousel) return;
    const buttons = document.querySelectorAll('#demo-videos button[data-target]');
    const updateActiveButton = index => {
        buttons.forEach(button => {
            button.setAttribute('aria-pressed', String(button.dataset.target === demos[index]));
        });
    };
    updateActiveButton(demoCarousel.state.index);
    demoCarousel.on('after:show', state => updateActiveButton(state.next));
    buttons.forEach(button => {
        const index = demos.indexOf(button.dataset.target);
        if (index < 0) return;
        button.addEventListener('click', () => {
            demoCarousel.state.next = index;
            demoCarousel.show();
        });
    });
    setupVideoCarouselPause();
});
