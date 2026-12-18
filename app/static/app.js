(function () {
  "use strict";

  // ---------- 图片预览 ----------
  var camera = document.getElementById("photo-camera");
  var gallery = document.getElementById("photo-gallery");
  var preview = document.getElementById("upload-preview");
  var placeholder = document.getElementById("upload-placeholder");
  var clearButton = document.getElementById("photo-clear");
  var objectUrl = null;

  function resetPreview() {
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
      objectUrl = null;
    }
    if (preview) {
      preview.removeAttribute("src");
      preview.hidden = true;
    }
    if (placeholder) {
      placeholder.hidden = false;
    }
    if (clearButton) {
      clearButton.hidden = true;
    }
  }

  function showPreview(file) {
    if (!preview || !placeholder) {
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      window.alert("图片超过 10MB，请换一张小一点的。");
      if (camera) { camera.value = ""; }
      if (gallery) { gallery.value = ""; }
      resetPreview();
      return;
    }
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
    }
    objectUrl = URL.createObjectURL(file);
    preview.src = objectUrl;
    preview.hidden = false;
    placeholder.hidden = true;
    if (clearButton) {
      clearButton.hidden = false;
    }
  }

  [camera, gallery].forEach(function (input) {
    if (!input) { return; }
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (file) {
        showPreview(file);
      }
    });
  });

  if (clearButton) {
    clearButton.addEventListener("click", function () {
      if (camera) { camera.value = ""; }
      if (gallery) { gallery.value = ""; }
      resetPreview();
    });
  }

  // ---------- 症状「无」互斥 ----------
  var symptomBoxes = Array.prototype.slice.call(
    document.querySelectorAll('input[name="symptoms"]')
  );
  var noneBox = document.querySelector('input[name="symptoms"][data-none]');

  symptomBoxes.forEach(function (box) {
    box.addEventListener("change", function () {
      if (box === noneBox) {
        if (box.checked) {
          symptomBoxes.forEach(function (other) {
            if (other !== noneBox) { other.checked = false; }
          });
        }
        return;
      }
      if (box.checked && noneBox) {
        noneBox.checked = false;
      }
    });
  });

  // ---------- 备注字数 ----------
  var note = document.getElementById("note");
  var noteCount = document.getElementById("note-count");
  if (note && noteCount) {
    var updateCount = function () {
      noteCount.textContent = String(note.value.length);
    };
    note.addEventListener("input", updateCount);
    updateCount();
  }

  // ---------- 删除确认 ----------
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var message = form.getAttribute("data-confirm") || "确定要删除吗？";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  // ---------- 打印 ----------
  document.querySelectorAll("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () {
      window.print();
    });
  });

  // ---------- 提交反馈 ----------
  var recordForm = document.querySelector(".record-form");
  var submitButton = document.getElementById("submit-button");
  if (recordForm && submitButton) {
    recordForm.addEventListener("submit", function () {
      if (!recordForm.checkValidity()) {
        return;
      }
      submitButton.disabled = true;
      submitButton.style.opacity = "0.75";
      submitButton.textContent = "正在记录…";
    });
  }
})();
