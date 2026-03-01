# Contributing to Kensington GIS Pipeline

Thank you for your interest in contributing! Here's how you can help.

---

## Getting Started

1. **Fork the repository**
   ```bash
   gh repo fork yunglele98/kensington-gis-pipeline --clone
   ```

2. **Create a feature branch**
   ```bash
   git checkout -b feature/your-feature-name
   ```

3. **Set up development environment**
   ```bash
   pip install -r requirements.txt
   ```

4. **Make your changes**
   - Edit files as needed
   - Keep commits focused and descriptive
   - Follow the coding style below

5. **Test your changes**
   ```bash
   python app.py  # Test web app
   python generate_dashboard.py  # Test dashboard
   ```

6. **Commit and push**
   ```bash
   git add .
   git commit -m "Add: description of changes"
   git push origin feature/your-feature-name
   ```

7. **Open a Pull Request**
   ```bash
   gh pr create
   ```

---

## Coding Style

- **Python:** PEP 8 (4-space indentation)
- **Functions:** Clear, descriptive names
- **Comments:** Document complex logic
- **Error handling:** Use try/except for external operations
- **Database:** Use parameterized queries (no SQL injection)

---

## Areas for Contribution

### High Priority
- [ ] REST API endpoints
- [ ] Advanced spatial analysis (buffer, intersect, merge)
- [ ] Performance optimization for large datasets
- [ ] PDF report generation

### Medium Priority
- [ ] WebSocket support for real-time updates
- [ ] User authentication system
- [ ] Custom layer styling UI
- [ ] Heat map visualization

### Low Priority
- [ ] Documentation improvements
- [ ] UI/UX enhancements
- [ ] Additional export formats
- [ ] Example notebooks

---

## Pull Request Guidelines

1. **Title:** Clear, concise description
2. **Description:** Explain what changed and why
3. **Testing:** Describe how to test the changes
4. **Documentation:** Update README/docs if needed
5. **Size:** Keep PRs focused (avoid large monolithic changes)

---

## Code Review Process

- Maintainer reviews code for:
  - Correctness and logic
  - Performance impact
  - Code style consistency
  - Test coverage
- Changes requested → address → re-review
- Approved → merge to master

---

## Commit Message Format

```
[Type]: Brief description

- Detailed explanation of change 1
- Detailed explanation of change 2
- Links to related issues

Types: Add, Fix, Improve, Update, Refactor, Docs, Test
```

---

## Questions?

- Check the [README](README.md)
- See [Web App Docs](docs/WEB_APP.md)
- Review [Database Docs](docs/DATABASE.md)
- Open an [Issue](https://github.com/yunglele98/kensington-gis-pipeline/issues)

---

**Thank you for contributing!** 🙏
